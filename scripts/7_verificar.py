"""Executa cada bloco com valores aleatorios, nas instrucoes e no pseudo-C, e compara o que cada um faz.
Uso: 7_verificar.py particoes 1.7.0"""
import importlib.util, os, random, re, sys, zlib
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from kalimba import R, muda_flags, sx
from programa import Programa

M = 0xFFFFFFFF
FICHA = re.compile(r'\s*(0x[0-9a-f]+|\d+|"(?:[^"\\]|\\.)*"|\(s8\)|\(s16\)|\(u8\)|\(u16\)|>>s|<<s|>>|<<|[+-]c\b|Div\.resto|\w+|.)')


class Maquina:
    def __init__(self, semente):
        self.s, self.r, self.mem, self.log, self.epoca = semente, {}, {}, [], 0
        for n in R + ['SP', 'Div', 'Div.resto', 'cmp', 'carry']:
            self.r[n] = self.h(n)
        self.r['0'] = 0

    def h(self, *x):
        return zlib.crc32(repr((self.s,) + x).encode())

    def byte(self, e):
        return self.mem.get(e & M, self.h('m', e & M, self.epoca) & 255)

    def le(self, t, e):
        n = int(t[1:]) // 8
        v = sum(self.byte(e + k) << 8 * k for k in range(n))
        return (sx(v, 8 * n) if t[0] == 's' else v) & M

    def grava(self, t, e, v):
        n = int(t[1:]) // 8
        self.log.append(('W', n, e & M, v & (1 << 8 * n) - 1))
        for k in range(n):
            self.mem[e + k & M] = v >> 8 * k & 255

    def chama(self, nome, args):
        self.log.append(('C', nome, tuple(args)))
        self.epoca += 1
        self.mem = {}
        for n in ('rMAC', 'r0', 'r1', 'r2', 'r3', 'Div', 'Div.resto', 'carry'):
            self.r[n] = self.h(n, self.epoca)
        return self.r['r0']

    def conta(self, o, a, b):
        d = b & M
        if o == '+': return a + b
        if o == '-': return a - b
        if o == '*': return a * b
        if o == '&': return a & b
        if o == '|': return a | b
        if o == '^': return a ^ b
        if o == '+c': return a + b + (self.r['carry'] & 1)
        if o == '-c': return a - b - (self.r['carry'] & 1)
        if o == '/': return a // b if b else 0
        if o == '%': return a % b if b else 0
        d = sx(d, 32)
        if o in ('>>', '>>s'): d = -d
        d = max(-32, min(32, d))
        if o.endswith('s'): a = sx(a, 32)
        return a << d if d >= 0 else a >> -d

    def valor(self, e):
        f = FICHA.findall(e) + ['']
        v, p = self._soma(f, 0)
        if f[p] != '':
            raise ValueError(e)
        return v & M

    def _soma(self, f, p):
        v, p = self._um(f, p)
        while f[p] in ('+', '-', '*', '&', '|', '^', '<<', '>>', '>>s', '<<s', '+c', '-c', '/', '%'):
            o = f[p]
            b, p = self._um(f, p + 1)
            v = self.conta(o, v, b) & M
        return v, p

    def _um(self, f, p):
        t = f[p]
        if t == '(':
            v, p = self._soma(f, p + 1)
            return v, p + 1
        if t in ('-', '~'):
            v, p = self._um(f, p + 1)
            return (-v if t == '-' else ~v) & M, p
        if t[0] == '(':
            v, p = self._um(f, p + 1)
            n = int(t[2:-1])
            v &= (1 << n) - 1
            return (sx(v, n) if t[1] == 's' else v) & M, p
        if t == '&':  # &FP[0x..]
            v, q = self._soma(f, p + 3)
            return (self.r['FP'] + v) & M, q + 1
        if f[p + 1] == '[':
            v, q = self._soma(f, p + 2)
            return self.le(t, v), q + 1
        if t[0].isdigit():
            return int(t, 0) & M, p + 1
        return self.r[t], p + 1

    def atribui(self, t):
        m = re.match(r'(.+?) (\+?=) (.*)', t)
        if not m:
            raise ValueError(t)
        e, o, d = m.groups()
        q = re.match(r'(.*) \((UU|US|SU|SS)\)$', d)
        v = self.valor(q.group(1)) ^ zlib.crc32(q.group(2).encode()) if q else self.valor(d)
        if o == '+=':
            v = self.valor(e) + v & M
        q = re.fullmatch(r'(u8|u16|u32)\[(.*)\]', e)
        if q:
            self.grava(q.group(1), self.valor(q.group(2)), v)
        elif e == 'Div':
            a, b = d.rsplit(' / ', 1)
            a, b = self.valor(a), self.valor(b)
            self.r['Div'], self.r['Div.resto'] = (a // b, a % b) if b else (0, 0)
        elif e != '0':
            self.r[e] = v


def original(m, ins, d):
    pilha, flag = [], None
    for pc, w, i in ins:
        t = i.txt
        if i.tipo in ('prologo', 'epilogo', 'laco', 'salto', 'retorno', 'salta_reg') or t == 'nada' or t.startswith('SP '):
            continue
        if i.tipo == 'cmp':
            flag = tuple(m.valor(x) for x in i.extra['cmp'])
        elif t.startswith('empilha '):
            pilha += [m.valor(x) for x in t[8:].split(', ')]
        elif i.tipo in ('chamada', 'chama_reg'):
            q = d.n_args(i)
            nome = d.nome_de(i.alvo) if i.tipo == 'chamada' else m.valor(t.split('*')[1])
            m.chama(nome, [m.r[R[k]] for k in range(2, 2 + q)] + pilha[::-1])
            pilha, flag = [], None
        else:
            c = re.match(r'se \((.+?)\) (.*)', t)
            if c:
                m.log.append(('S', c.group(1), flag))
                if m.h(flag, c.group(1)) & 1:
                    m.atribui(c.group(2))
                continue
            m.atribui(t)
            if muda_flags(i):
                flag = (m.r[R[i.dst[0]]], 0)
    for x in pilha:
        m.log.append(('P', x))
    return flag


def gerado(m, linhas):
    for t in linhas:
        t = t.rstrip(';')
        c = re.match(r'if \(@(.*?)@(.*?)@(.*?)@\) (.*)', t)
        if c:
            cond, a, b, resto = c.groups()
            flag = None if a == 'flags' else (m.valor(a), m.valor(b))
            m.log.append(('S', cond, flag))
            if m.h(flag, cond) & 1:
                m.atribui(resto)
            continue
        c = re.match(r'empilha\((.*)\)$', t)
        if c:
            m.log.append(('P', m.valor(c.group(1))))
            continue
        c = re.match(r'(r0 = )?(\(\*.*?\)|[A-Za-z_]\w*)@\((.*)\)$', t)
        if c:
            nome = c.group(2)
            nome = m.valor(nome[2:-1]) if nome[0] == '(' else nome
            m.chama(nome, [m.valor(x) for x in c.group(3).split('@, ')] if c.group(3) else [])
            continue
        m.atribui(t)


if __name__ == '__main__':
    e = importlib.util.spec_from_file_location('dec', os.path.join(AQUI, '6_decompilar.py'))
    dec = importlib.util.module_from_spec(e)
    e.loader.exec_module(dec)
    p = Programa(sys.argv[1], sys.argv[2])
    d = dec.Decompilador(p)
    d.marca = '@'  # separa argumentos e condicoes sem ambiguidade
    tot = pulados = 0
    ruins = []
    for f in p.funcoes.values():
        B, S, ent, sai = d._vida(f)
        fora = d._flags_fora(B, S)
        for b, ins in B.items():
            if any(not i.certo or 'desempilha' in i.txt or 'cond' in i.extra and i.tipo != 'op' or i.txt == 'SP += rMAC' for _, _, i in ins):
                pulados += 1
                continue
            tot += 1
            linhas, flag, ret = d._bloco(ins, sai[b], fora[b])
            for s in (1, 2):
                a, c = Maquina(s), Maquina(s)
                try:
                    fa = original(a, ins, d)
                    gerado(c, linhas)
                    fim = ins[-1][2]
                    dif = a.log != c.log and 'efeitos'
                    if not dif and fim.tipo not in ('retorno', 'salta_reg'):
                        dif = next((R[r] for r in sorted(sai[b]) if r and a.r[R[r]] != c.r[R[r]]), None)
                    if not dif and (fora[b] or fim.tipo == 'salto' and fim.cond != 'sempre') and fa is not None:
                        dif = (not flag or tuple(c.valor(x) for x in flag) != fa) and 'condicao'
                    if not dif and ret and fim.tipo == 'retorno':
                        dif = c.valor(ret) != a.r['r0'] and 'retorno'
                    if not dif and fim.tipo == 'laco':
                        dif = c.valor(ret) != a.r['r10'] and 'contagem do laco'
                    if not dif and ret and fim.tipo == 'salta_reg':
                        dif = c.valor(ret) != a.valor(fim.txt.split('*')[1]) and 'destino'
                except (ValueError, KeyError, IndexError) as x:
                    dif = f'nao avaliado: {x!r}'
                if dif:
                    ruins.append((b, dif, ins, linhas, flag))
                    break
    print(p.versao, 'blocos comparados', tot, 'diferentes', len(ruins), 'pulados (instrucao sem significado)', pulados)
    for b, dif, ins, linhas, flag in ruins[:int(sys.argv[3]) if len(sys.argv) > 3 else 5]:
        print(f'\n{b:06x} {dif}\n  ', ' ; '.join(i.txt or i.tipo for _, _, i in ins)[:700], '\n  ', ' '.join(linhas)[:700], '\n  ', flag)
