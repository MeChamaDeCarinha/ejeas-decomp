"""Traduz as expressoes internas do decompilador para C com a mesma semantica de 32 bits."""
import json, re
from kalimba import FLASH, num

FICHA = re.compile(r'\s*(0x[0-9a-f]+|\d+|\(s8\)|\(s16\)|\(u8\)|\(u16\)|>>s|<<s|>>|<<|Div\.resto|\w+|.)')
FUNCOES = {'vai_um', 'empresta', 'parte_alta', 'parte_meio', 'parte_baixa'}
CONST = re.compile(r'-?(0x[0-9a-f]+|\d+)$')
NEGA = {'==': '!=', '!=': '==', '<': '>=', '>=': '<', '>': '<=', '<=': '>'}


class Expr:
    """texto C; op = operador de fora ('' quando e um termo simples)."""

    def __init__(self, t, op=''):
        self.t, self.op = t, op

    def par(self, junto=''):
        return self.t if not self.op or self.op == junto else f'({self.t})'


class EmC:
    def __init__(self, texto, teste=False):
        self.texto, self.teste, self.ids = texto, teste, {}  # endereco -> texto da flash ou None; teste = chamadas de mentira

    def expr(self, e):
        f = FICHA.findall(e) + ['']
        v, p = self._soma(f, 0)
        assert f[p] == '', e
        return v

    def c(self, e):
        return self.expr(e).t

    def _soma(self, f, p):
        a, p = self._um(f, p)
        while f[p] in ('+', '-', '*', '&', '|', '^', '<<', '>>', '>>s', '<<s', '/', '%'):
            o = f[p]
            b, p = self._um(f, p + 1)
            a = self._conta(a, o, b)
        return a, p

    def _conta(self, a, o, b):
        if o in ('/', '%'):
            return Expr(f"{'DIV' if o == '/' else 'RESTO'}{'64' if a.t == 'MAC' else ''}({a.t}, {b.t})")
        if o in ('<<', '>>', '>>s', '<<s'):
            k = int(b.t, 0) if CONST.match(b.t) else None
            if o == '<<s' or k is None or k < 0 or k > 31 or CONST.match(a.t):
                return Expr(f"{'ASL' if o[-1] == 's' else 'LSL'}({a.t}, {b.t if o[0] == '<' else '-' + b.par()})")
            if o == '>>s':
                return Expr(f'SAR({a.t}, {k})')
            return Expr(f'{a.par()} {o} {k}', o)
        junto = o if o in '+|&^' else ''
        if b.t[0] == '-' and CONST.match(b.t) and o in '+-':
            o, b = '-+'[o == '-'], Expr(b.t[1:])
            return Expr(f"{a.par('+')} {o} {b.t}", '+' if o == '+' else '-')
        return Expr(f'{a.par(junto)} {o} {b.par()}', o)

    def _um(self, f, p):
        t = f[p]
        if t == '(':
            v, p = self._soma(f, p + 1)
            assert f[p] == ')'
            return v, p + 1
        if t in ('-', '~'):
            v, p = self._um(f, p + 1)
            if CONST.match(v.t) and t == '-':
                return Expr('-' + v.t), p
            return Expr(t + v.par(), 'un'), p
        if t[0] == '(':
            v, p = self._um(f, p + 1)
            return Expr(f"EXT_{t[1:-1].upper()}({v.t})"), p
        if t == '&':  # &FP[0x..]
            v, q = self._soma(f, p + 3)
            return Expr(f'FP + {v.t}' if v.t[0] != '-' else f'FP - {v.t[1:]}', '+'), q + 1
        if f[p + 1] == '[':
            v, q = self._soma(f, p + 2)
            return Expr(self.mem(t, v)), q + 1
        if f[p + 1] == '(':
            args, q = [], p + 2
            while True:
                v, q = self._soma(f, q)
                args.append(v.t)
                q += 1
                if f[q - 1] == ')':
                    return Expr(f"{t}({', '.join(args)})"), q
        if t[0].isdigit():
            v = int(t, 0)
            s = self.texto(v) if v >= FLASH else None
            return Expr(f'TXT({t}, {json.dumps(s)})' if s is not None else t), p + 1
        return Expr({'Div.resto': 'Div_resto'}.get(t, t)), p + 1

    def mem(self, t, v):
        if t == 'u32':
            m = re.fullmatch(r'FP(?: ([+-]) (0x\w+|\d+))?', v.t)
            if m:
                return f"{'pilha' if m.group(1) == '-' else 'local'}_{int(m.group(2) or '0', 0):x}"
            if re.fullmatch(r'0x\w+', v.t) and int(v.t, 16) < FLASH:
                return f'g_{int(v.t, 16):x}'
        return f'{t.upper()}({v.t})'

    def condicao(self, flag, c, nega=False):
        a, b = flag or ('CONDICAO_DESCONHECIDA', '0')
        a, b = self.expr(a), self.expr(b)
        if c in ('neg', 'pos'):
            c, b = '<' if c == 'neg' else '>=', Expr('0')
        assert c in NEGA or c[:-1] in NEGA, c
        u = c.endswith('u')
        o = c[:-1] if u else c
        o = NEGA[o] if nega else o
        if a.t.startswith(('empresta(', 'vai_um(')) and b.t == '0':
            return a.t if o == '!=' else '!' + a.t
        s = '' if u or o in ('==', '!=') else '(s32)'
        if u and CONST.match(a.t):
            s = '(u32)'
        return f"{s}{a.par()} {o} {b.t if CONST.match(b.t) else s + b.par()}"

    def linha(self, t):
        """Uma linha interna (com marcas @) -> comando C."""
        t = t.rstrip(';')
        m = re.match(r'if \(@(.*?)@(.*?)@(.*?)@\) (.*)', t)
        if m:
            return f'if ({self.condicao(m.groups()[1:3], m.group(1))}) {self.linha(m.group(4))}'
        m = re.match(r'(r0 = )?(\(\*.*?\)|\w+)@\((.*)\)$', t)
        if m:
            regs, _, pilha = m.group(3).partition('@;')
            regs = [self.c(x) for x in regs.split('@, ') if x]
            pilha = [self.c(x) for x in pilha.split('@, ') if x]
            nome, nargs = m.group(2), len(regs)
            if nome[0] == '(':
                nome = 'CHAMA'
                regs = [self.c(m.group(2)[2:-1])] + (regs + ['0'] * 4)[:4]
                ch = f"CHAMA({', '.join(regs)})"
            elif nome == 'log_printf' and pilha and not m.group(1) and not self.teste:
                return f"LOG({', '.join(pilha)});"
            else:
                ch = f"{nome}({', '.join(regs)})"
            if self.teste and nome != 'copia':
                alvo = [regs.pop(0)] if nome == 'CHAMA' else [f'{self.ids[nome]:#x}']
                ch = f"FALSA({', '.join(alvo + [str(nargs)] + (regs + ['0'] * 4)[:4])})"
            if pilha:
                ch = f"{'COM_PILHA' if m.group(1) else 'COM_PILHA_'}({ch}, {', '.join(pilha)})"
            return (m.group(1) or '') + ch + ';'
        m = re.match(r'empilha\((.*)\)$', t)
        if m:
            return f'EMPILHA({self.c(m.group(1))});'
        m = re.match(r'NAO_TRADUZIDA\((.*)\)$', t)
        if m:
            return f'NAO_TRADUZIDA({json.dumps(m.group(1))});'
        m = re.match(r'(\w+\[.*?\]|\w+) (\+=|-=|=) (.*)', t)
        e, o, d = m.groups()
        q = re.fullmatch(r'(u8|u16|u32)\[(.*)\]', e)
        if q:
            v = self.mem(q.group(1), self.expr(q.group(2)))
            e = v if q.group(1) == 'u32' else 'W' + v[1:]
        return f'{e} {o} {self.c(d)};'
