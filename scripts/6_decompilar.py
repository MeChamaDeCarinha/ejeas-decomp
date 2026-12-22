"""Gera pseudo-C de todas as funcoes. Uso: 6_decompilar.py particoes 1.7.0 saida.c"""
import collections, json, os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kalimba import COND, FLASH, R, muda_flags
from programa import Programa

NEG = {'==': '!=', '!=': '==', '<u': '>=u', '>=u': '<u', '<': '>=', '>=': '<', '>': '<=', '<=': '>',
       '>u': '<=u', '<=u': '>u', 'neg': 'pos', 'pos': 'neg', 'v': 'nv', 'nv': 'v'}
REG = re.compile(r'\b(rMAC|rLink|r1[05]|r\d)\b')
CONST = re.compile(r'-?(0x[0-9a-f]+|\d+)')
ID = {n: k for k, n in enumerate(R)}
SIMPLES = re.compile(r'[\w.]+|"(?:[^"\\]|\\.)*"|\w+\([^()]*\)|\w+\[[^\[\]]*\]|-\w+|&FP\[\w+\]')


def par(e):
    if SIMPLES.fullmatch(e):
        return e
    if e[0] == '(':  # ja esta entre parenteses?
        n = 0
        for k, c in enumerate(e):
            n += (c == '(') - (c == ')')
            if n == 0:
                break
        if k == len(e) - 1:
            return e
    return f'({e})'


def texto_c(s):
    return json.dumps(s, ensure_ascii=False)


class Decompilador:
    marca = ''

    def __init__(self, p):
        self.p = p
        self.args, self.devolve = {}, set()
        self.tabelas = {}
        self.divergentes = 0
        for f in p.funcoes.values():
            self._tabelas(f)
            defs = set()
            for _, _, i in f.ins:
                if i.tipo == 'chama_reg':
                    i.extra['args'] = next((k for k in range(4) if k + 2 not in defs), 4)
                defs = set() if i.tipo not in ('op', 'cmp') else defs | set(i.dst)
        for _ in range(4):
            novo = {a: self._vivos(f) for a, f in p.funcoes.items()}
            if novo == self.args:
                break
            self.args = novo

    def _tabelas(self, f):
        for n, (pc, w, i) in enumerate(f.ins):
            if i.tipo != 'salta_reg':
                continue
            for q, _, j in reversed(f.ins[max(0, n - 4):n]):
                m = re.search(r'u32\[(r\w+) \+ (0x78\w+)\]', j.txt)
                if m:
                    o, alvos = int(m.group(2), 16) - FLASH, []
                    while o + 4 <= len(self.p.dados) and len(alvos) < 512:
                        v = struct.unpack_from('<I', self.p.dados, o)[0]
                        if not v & 1 or not f.inicio <= v - 1 < f.fim:
                            break
                        alvos.append(v - 1)
                        o += 4
                    if alvos:
                        self.tabelas[pc] = alvos
                    break

    def _blocos(self, f):
        cortes = {f.inicio}
        for n, (pc, w, i) in enumerate(f.ins):
            if i.tipo in ('salto', 'laco', 'retorno', 'salta_reg'):
                if i.alvo is not None and f.inicio <= i.alvo < f.fim:
                    cortes.add(i.alvo)
                if n + 1 < len(f.ins):
                    cortes.add(f.ins[n + 1][0])
            cortes.update(self.tabelas.get(pc, ()))
        B, atual = {}, None
        for t in f.ins:
            if t[0] in cortes:
                atual = B[t[0]] = []
            atual.append(t)
        ordem = sorted(B)
        S = {}
        for k, b in enumerate(ordem):
            pc, _, i = B[b][-1]
            s = set()
            if i.tipo == 'salto':
                s.add(i.alvo)
            if i.tipo == 'salta_reg':
                s.update(self.tabelas.get(pc, ()))
            if not (i.tipo in ('retorno', 'salta_reg') or i.tipo == 'salto' and i.cond == 'sempre') and k + 1 < len(ordem):
                s.add(ordem[k + 1])
            S[b] = {x for x in s if x in B}
        # laco de hardware: quem sai do corpo para o fim do laco tambem pode voltar ao inicio
        for k, b in enumerate(ordem):
            i = B[b][-1][2]
            if i.tipo == 'laco' and k + 1 < len(ordem):
                for c in ordem[k + 1:]:
                    if c >= i.alvo:
                        break
                    if i.alvo in S[c]:
                        S[c].add(ordem[k + 1])
        return B, S

    def n_args(self, i):
        return i.extra['args'] if i.tipo == 'chama_reg' else 3 if i.alvo == 0xC else self.args.get(i.alvo, 0)

    def nome_de(self, alvo):
        g = self.p.funcoes.get(alvo)
        return g.nome if g else 'memcpy' if alvo == 0xC else f'func_{alvo:06x}'

    def _uso(self, i):
        if i.tipo in ('chamada', 'chama_reg'):
            n = self.n_args(i)
            src = set(i.src) if i.tipo == 'chama_reg' else set()
            return (src - {2, 3} | {ID[r] for r in REG.findall(i.txt)} | set(range(2, 2 + n)),
                    set() if 'cond' in i.extra else {1, 2, 3, 4, 5})
        d = set(i.dst)
        return (set(i.src) | d, set()) if 'cond' in i.extra else (set(i.src), d)

    @staticmethod
    def _flags(ins, saida):
        """Para cada instrucao: alguem usa as condicoes deixadas depois dela? No fim, antes da primeira."""
        usa, v = [], saida
        for _, _, i in reversed(ins):
            if i.tipo == 'salto' and i.cond != 'sempre':
                v = True
            usa.append(v)
            if 'cond' in i.extra:
                v = True
            elif muda_flags(i) or i.tipo in ('chamada', 'chama_reg'):
                v = False
        return usa[::-1], v

    def _vida(self, f):
        B, S = self._blocos(f)
        ent = {b: set() for b in B}
        sai = {b: set() for b in B}
        muda = True
        while muda:
            muda = False
            for b in sorted(B, reverse=True):
                v = set().union(*(ent[s] for s in S[b])) if S[b] else set()
                ult = B[b][-1][2]
                if ult.tipo == 'retorno' or not S[b]:
                    v = v | {2}
                sai[b] = set(v)
                for _, _, i in reversed(B[b]):
                    u, d = self._uso(i)
                    v = (v - d) | u
                if v != ent[b]:
                    ent[b], muda = v, True
        return B, S, ent, sai

    def _vivos(self, f):
        ent = self._vida(f)[2]
        v = ent[f.inicio] & {2, 3, 4, 5}
        # r0 so conta como parametro se alguma instrucao o le
        if v == {2} and not self._le_r0(f):
            return 0
        return max(v) - 1 if v else 0

    def _le_r0(self, f):
        for _, _, i in f.ins:
            u, d = self._uso(i)
            if 2 in u:
                return True
            if 2 in d or i.tipo in ('salto', 'retorno'):
                return i.tipo == 'salto'
        return False

    # ---------- texto ----------
    def _mem(self, e):
        e = re.sub(r'&FP\[(-?)(\w+)\]', lambda m: f"&{'pilha' if m.group(1) else 'local'}_{int(m.group(2), 0):x}", e)

        def troca(m):
            t, a = m.group(1), m.group(2)
            q = re.fullmatch(r'FP(?: ([+-]) (\w+))?', a)
            if q:
                n = int(q.group(2) or '0', 0)
                nome = f'pilha_{n:x}' if q.group(1) == '-' else f'local_{n:x}'
                return nome if t == 'u32' else f'{nome}.{t}'
            if re.fullmatch(r'0x\w+', a) and int(a, 16) < FLASH:
                return f'g_{int(a, 16):x}' + ('' if t == 'u32' else f'.{t}')
            return f'{t.upper()}({a})'
        ant = None
        while ant != e:
            ant, e = e, re.sub(r'\b([su](?:8|16|32))\[([^\[\]]*)\]', troca, e)
        return e

    def _const(self, e):
        def troca(m):
            t = self.p.texto(int(m.group(), 16))
            return texto_c(t) if t is not None else m.group()
        return re.sub(r'\b0x78\w{6}\b', troca, e)

    def _troca(self, e, val):
        return REG.sub(lambda m: par(val[m.group()]) if m.group() in val else m.group(), e)

    def _bloco(self, ins, vivos, flag_fora=False):
        """Junta expressoes de uso unico. Devolve linhas, comparacao valida no fim e valor de retorno.

        `val` guarda definicoes ainda nao escritas. Regra: antes de mudar um registrador ou a memoria,
        tudo que cita o valor antigo e escrito (`solta`). Assim cada texto vale no ponto em que aparece.
        """
        usa_flag, _ = self._flags(ins, flag_fora)
        linhas, val, pilha, flag, ntemp, div_lido = [], {}, [], None, 0, False
        fim = ins[-1][2]

        def textos(i):
            """Trechos em que a instrucao le registradores."""
            if i.tipo == 'cmp':
                return list(i.extra['cmp'])
            if i.tipo == 'laco':
                return ['r10']
            if i.tipo in ('chamada', 'chama_reg'):
                return [R[k] for k in range(2, 2 + self.n_args(i))] + [i.txt]
            t = i.txt
            m = re.match(r'(se \(.+?\) )?(\S+|\w+\[.*?\]) (\+?=) (.*)', t)
            if not m or t.startswith('SP '):
                return [t]
            return [m.group(4)] + ([m.group(2)] if '[' in m.group(2) or m.group(1) or m.group(3) == '+=' else [])

        lidos = [collections.Counter(REG.findall(' '.join(textos(i)))) for _, _, i in ins]

        def usos(r, n):
            """Leituras do valor de r a partir da instrucao n, ate ele ser trocado."""
            q = 0
            for k in range(n, len(ins)):
                q += lidos[k][r]
                if ID[r] in self._uso(ins[k][2])[1]:
                    return q
            return q + (0 if ID[r] not in vivos else 1 if fim.tipo == 'retorno' and r == 'r0' else 2)

        def cita(e, r):
            return re.search(rf'\b{re.escape(r)}\b', e)

        def escreve(r):
            e = val.pop(r)
            if e != r:
                linhas.append(f'{r} = {e};')

        def solta(teste, n):
            """Escreve tudo que satisfaz o teste porque vai deixar de valer."""
            nonlocal flag, ntemp
            for r in list(val):
                if teste(val[r]):
                    if r == 'Div' and div_lido:
                        val.pop(r)
                        continue
                    escreve(r)
            for k, e in enumerate(pilha):
                if teste(e):
                    ntemp += 1
                    linhas.append(f'arg{ntemp} = {e};')
                    pilha[k] = f'arg{ntemp}'
            if flag and usa_flag[n]:
                nova = []
                for nome, e in zip(('cmp_a', 'cmp_b'), flag):
                    if teste(e):
                        linhas.append(f'{nome} = {e};')
                        e = nome
                    nova.append(e)
                flag = tuple(nova)

        def le_tudo(lista, n):
            for e in lista:  # primeiro escreve o que nao pode ser embutido
                for r in dict.fromkeys(REG.findall(e)):
                    if r in val and not CONST.fullmatch(val[r]) and (usos(r, n) > 1 or len(val[r]) > 100):
                        escreve(r)
            saida = [self._troca(e, val) for e in lista]
            for r in set(REG.findall(' '.join(lista))):
                if r in val and usos(r, n) <= lidos[n][r]:
                    val.pop(r)
            return saida

        def define(r, n):
            """r vai receber outro valor."""
            val.pop(r, None)
            solta(lambda e: cita(e, r), n - 1)

        def memoria(e):
            return '[' in e.replace('&FP[', '')

        for n, (pc, w, i) in enumerate(ins):
            t = i.txt
            if i.tipo in ('prologo', 'epilogo', 'laco', 'salto', 'retorno', 'salta_reg') or t == 'nada' or t.startswith('SP '):
                continue
            if i.tipo == 'cmp' and 'cond' not in i.extra:
                x = le_tudo(i.extra['cmp'], n)
                flag = tuple(x) if usa_flag[n] else None
                continue
            if t.startswith('empilha ') and i.certo:
                pilha += le_tudo(t[8:].split(', '), n)
                continue
            if i.tipo in ('chamada', 'chama_reg'):
                regs = [R[k] for k in range(2, 2 + self.n_args(i))]
                nome = [t.split('*')[1]] if i.tipo == 'chama_reg' else []
                x = le_tudo(regs + nome, n)
                a = x[:len(regs)] + pilha[::-1]
                nome = f'(*{par(x[-1])})' if nome else self.nome_de(i.alvo)
                pilha = []
                val.pop('Div', None)
                cond = i.extra.get('cond')
                volta = usos('r0', n + 1) > 0
                if cond is None:
                    for k in range(1, 6):
                        val.pop(R[k], None)
                solta(lambda e: memoria(e) or cond is not None or any(cita(e, R[k]) for k in range(1, 6)), n - 1)
                ch = f"{nome}{self.marca}({(self.marca + ', ').join(a)})"
                ch = f'r0 = {ch};' if volta else f'{ch};'
                linhas.append(ch if cond is None else f'if ({self._cond(flag, COND[cond])}) {ch}')
                flag = None
                continue
            m = re.match(r'(?:se \((.+?)\) )?(\w+\[.*?\]|\S+) (\+?=) (.*)', t)
            if not m or not i.certo or i.tipo == 'cmp':
                for r in list(val):
                    escreve(r)
                for r in i.dst:
                    define(R[r], n)
                linhas.append(f'{t};')
                if i.tipo == 'cmp' or muda_flags(i):
                    flag = None
                continue
            cond, esq, op, dire = m.groups()
            if cond or op == '+=':
                if esq in val:
                    escreve(esq)
                x, = le_tudo([dire], n)
                solta(lambda e: cita(e, esq), n if cond else n - 1)
                fl = flag or ('flags', '0')
                c = '@%s@%s@%s@' % (cond, *fl) if self.marca else self._cond(flag, cond) if cond else ''
                linhas.append((f'if ({c}) ' if cond else '') + f'{esq} {op} {x};')
                if not cond:
                    flag = (esq, '0')
                continue
            if esq == 'Div':
                a, b = dire.split(' / ')
                a, b = le_tudo([a, b], n)
                solta(lambda e: cita(e, 'Div'), n - 1)
                val['Div'], div_lido = f'{par(a)} / {par(b)}', False
                partes = par(a), par(b)
                continue
            if '[' in esq:
                x, e = le_tudo([dire, esq], n)
                solta(memoria, n)
                linhas.append(f'{e} = {x};')
                continue
            if 'Div' in dire:
                x = dire
                if 'Div' in val:
                    x = f"{partes[0]} {'%' if 'resto' in dire else '/'} {partes[1]}"
                    div_lido = True
            else:
                x, = le_tudo([dire], n)
            define(esq, n)
            seta = muda_flags(i)
            if usos(esq, n + 1) == 0:
                if seta:
                    flag = (x, '0')
                continue
            if re.search(r'\((UU|US|SU|SS)\)$', x):
                linhas.append(f'{esq} = {x};')
                flag = (esq, '0')
                continue
            val[esq] = x
            if seta:
                flag = None
                if usa_flag[n]:
                    if x != esq:
                        escreve(esq)
                    flag = (esq, '0')
        ret = None
        if fim.tipo == 'retorno' and 2 in vivos:
            ret = val.pop('r0', 'r0')
        elif fim.tipo == 'laco':
            ret = val.get('r10', 'r10') if 12 not in vivos or CONST.fullmatch(val.get('r10', '')) else 'r10'
            if 12 not in vivos:
                val.pop('r10', None)
        elif fim.tipo == 'salta_reg':
            r = fim.txt.split('*')[1]
            ret = val.pop(r, r)
        for q in pilha:
            linhas.append(f'empilha({q});')
        for r in list(val):
            if fim.tipo != 'retorno' and (not div_lido if r == 'Div' else ID[r] in vivos):
                escreve(r)
        return linhas, flag, ret

    def _cond(self, flag, c):
        a, b = flag or ('flags', '0')
        if c in ('neg', 'pos'):
            return f"{par(a)} {'<' if c == 'neg' else '>='} {b}"
        if c in ('v', 'nv', '?'):
            return f'cond_{c}({a}, {b})'
        if c.endswith('u'):
            return f'(u32){par(a)} {c[:-1]} (u32){par(b)}'
        return f'{par(a)} {c} {par(b)}'

    def _flags_fora(self, B, S):
        precisa = {b: False for b in B}
        while True:
            fora = {b: any(precisa[s] for s in S[b]) for b in B}
            novo = {b: self._flags(B[b], fora[b])[1] for b in B}
            if novo == precisa:
                return fora
            precisa = novo

    def _herda(self, B, S, conds):
        """Bloco que salta sem comparar usa a comparacao dos blocos anteriores, se for a mesma e ainda valer."""
        antes = collections.defaultdict(list)
        for b in S:
            for s in S[b]:
                antes[s].append(b)
        mudou = True
        while mudou:
            mudou = False
            for b in B:
                if conds[b] or not antes[b] or any(muda_flags(i) or i.tipo in ('chamada', 'chama_reg') for _, _, i in B[b]):
                    continue
                c = {conds[a] for a in antes[b]}
                if len(c) != 1 or None in c:
                    continue
                fl = c.pop()
                e = ' '.join(fl)
                if any(re.search(rf'\b{R[r]}\b', e) for _, _, i in B[b] for r in i.dst if r) or \
                        '[' in e and any(re.match(r'u\d+\[.*?\] = ', i.txt) for _, _, i in B[b]):
                    continue
                conds[b] = fl
                mudou = True

    def funcao(self, f):
        B, S, ent, sai = self._vida(f)
        ordem = sorted(B)
        pos = {b: n for n, b in enumerate(ordem)}
        cod, conds, rets, fim = {}, {}, {}, {}
        fora = self._flags_fora(B, S)
        for b in ordem:
            cod[b], conds[b], rets[b] = self._bloco(B[b], sai[b], fora[b])
            fim[b] = B[b][-1]
        self._herda(B, S, conds)
        # origem dos saltos por posicao de bloco
        origem = collections.defaultdict(list)
        for b in ordem:
            pc, _, i = fim[b]
            if i.tipo == 'salto' and i.alvo in pos:
                origem[pos[i.alvo]].append(pos[b])
            for a in self.tabelas.get(pc, ()):
                origem[pos[a]].append(pos[b])
            if i.tipo == 'laco':
                pass
        saida, rotulos = [], set()

        def externo(lo, hi, dentro_lo, dentro_hi):
            return any(not dentro_lo <= o < dentro_hi for q in range(lo, hi) for o in origem[q])

        def vai(alvo, sai_laco, nivel, prox):
            if alvo == prox:
                return
            if alvo == sai_laco:
                saida.append((nivel, 'break;'))
                return
            if alvo not in pos:
                g = self.p.funcoes.get(alvo)
                saida.append((nivel, f"return {g.nome if g else 'loc_%06x' % alvo}();  /* salto final */"))
                return
            rotulos.add(alvo)
            saida.append((nivel, f'goto L_{alvo:06x};'))

        def end(n):
            return ordem[n] if n < len(ordem) else None

        def emite(lo, hi, nivel, prox, lacos, sai_laco=None):
            n = lo
            while n < hi:
                b = ordem[n]
                saida.append((-1, b))
                # laco com teste no fim
                volta = [o for o in origem[n] if n <= o < hi]
                if volta and n not in lacos:
                    j = max(volta)
                    if not externo(n + 1, j + 1, n, j + 1):
                        i = fim[ordem[j]][2]
                        saida.pop()
                        saida.append((nivel, 'do {' if i.cond != 'sempre' else 'for (;;) {'))
                        emite(n, j + 1, nivel + 1, None if i.cond != 'sempre' else b, lacos | {n, ('f', j)}, end(j + 1))
                        saida.append((nivel, '}' if i.cond == 'sempre' else f'}} while ({self._cond(conds[ordem[j]], i.cond)});'))
                        n = j + 1
                        continue
                for t in cod[b]:
                    saida.append((nivel, t))
                pc, _, i = fim[b]
                seg = prox if n == hi - 1 else end(n + 1)
                cai = end(n + 1)
                if ('f', n) in lacos:
                    n += 1
                    continue
                if i.tipo == 'retorno':
                    saida.append((nivel, f'return {rets[b]};' if rets[b] and f.inicio in self.devolve else 'return;'))
                elif i.tipo == 'salta_reg':
                    tab = self.tabelas.get(pc)
                    if tab:
                        idx = re.search(r'\[(.*?) \+ 0x78', rets[b] or '')
                        saida.append((nivel, f"switch ({re.sub(r'^[(]*(.*?)[)]* << 2[)]*$', r'\1', idx.group(1)) if idx else 'indice'}) {{  /* tabela */"))
                        for a in dict.fromkeys(tab):
                            c = ' '.join(f'case {k}:' for k, x in enumerate(tab) if x == a)
                            rotulos.add(a)
                            saida.append((nivel + 1, f'{c} goto L_{a:06x};'))
                        saida.append((nivel, '}'))
                    else:
                        saida.append((nivel, f"return (*{par(rets[b] or 'reg')})();"))
                elif i.tipo == 'laco':
                    k = pos.get(i.alvo)
                    if k and n < k <= hi and not externo(n + 1, k, n, k):
                        saida.append((nivel, f'repete ({rets[b]}) {{'))
                        emite(n + 1, k, nivel + 1, i.alvo, lacos)
                        saida.append((nivel, '}'))
                        n = k
                        continue
                    saida.append((nivel, f'/* repete {rets[b]} vezes ate {i.alvo:06x} */'))
                elif i.tipo == 'salto' and i.cond == 'sempre':
                    vai(i.alvo, sai_laco, nivel, seg)
                elif i.tipo == 'salto':
                    k = hi if i.alvo == prox and i.alvo is not None else pos.get(i.alvo)
                    if k == hi and i.alvo != prox:
                        k = None
                    if k is not None and n + 1 < k <= hi and not externo(n + 1, k, n, k):
                        ult = fim[ordem[k - 1]][2]
                        m = pos.get(ult.alvo) if ult.tipo == 'salto' and ult.cond == 'sempre' else None
                        if ult.tipo == 'salto' and ult.cond == 'sempre' and ult.alvo == prox and k < hi:
                            m = hi
                        saida.append((nivel, f'if ({self._cond(conds[b], NEG.get(i.cond, i.cond))}) {{'))
                        if m and k < m <= hi and not externo(k, m, n, m):
                            dp = end(m) if m < hi else prox
                            emite(n + 1, k, nivel + 1, dp, lacos, sai_laco)
                            saida.append((nivel, '} else {'))
                            emite(k, m, nivel + 1, dp, lacos, sai_laco)
                            saida.append((nivel, '}'))
                            n = m
                            continue
                        emite(n + 1, k, nivel + 1, i.alvo if k < hi else prox, lacos, sai_laco)
                        saida.append((nivel, '}'))
                        n = k
                        continue
                    saida.append((nivel, f'if ({self._cond(conds[b], i.cond)})'))
                    q = len(saida)
                    vai(i.alvo, sai_laco, nivel + 1, None)
                    if len(saida) == q:
                        saida.append((nivel + 1, ';'))
                if n == hi - 1 and cai != prox and cai and not (
                        i.tipo in ('retorno', 'salta_reg') or i.tipo == 'salto' and i.cond == 'sempre'):
                    vai(cai, sai_laco, nivel, prox)
                n += 1

        emite(0, len(ordem), 1, None, frozenset())
        ruim = self._confere(saida, S)
        self.divergentes += ruim
        n = self.args.get(f.inicio, 0)
        cab = f"{'u32' if f.inicio in self.devolve else 'void'} {f.nome}({', '.join('u32 r%d' % k for k in range(n)) or 'void'})"
        quem = sorted(f.chamada_por)
        out = [f"/* {f.inicio:06x}, {f.fim - f.inicio} bytes" + (f"; chamada por {', '.join(self.p.funcoes[q].nome for q in quem[:6])}"
               + (f' e mais {len(quem) - 6}' if len(quem) > 6 else '') if quem else '') + ' */', cab + ' {']
        for nv, t in saida:
            if nv == -1:
                if t in rotulos:
                    out.append(f'L_{t:06x}:;')
            else:
                out.append('    ' * nv + self._const(self._mem(t)))
        out.append('}\n')
        return '\n'.join(out)

    @staticmethod
    def _confere(saida, S):
        """Refaz o fluxo lendo o pseudo-C pronto e compara com os saltos originais."""
        par_de, senao, pilha = {}, {}, []
        for n, (nv, t) in enumerate(saida):
            if nv == -1:
                continue
            if t.startswith('}'):
                a = pilha.pop()
                par_de[n] = a
                if t == '} else {':
                    senao[a] = n
                    pilha.append(n)
                else:
                    par_de[a] = n
                    if a in par_de and saida[a][1] == '} else {':
                        par_de[par_de_abre[a]] = n
            elif t.endswith('{') or t.endswith('/* tabela */'):
                pilha.append(n)
            if t == '} else {':
                par_de_abre = locals().get('par_de_abre') or {}
                par_de_abre[n] = a
        pde = locals().get('par_de_abre') or {}

        def laco_de(n):
            prof = 0
            for k in range(n - 1, -1, -1):
                nv, t = saida[k]
                if nv == -1:
                    continue
                if t.startswith('}') and t != '} else {':
                    prof += 1
                elif t.endswith('{') and t != '} else {':
                    if prof:
                        prof -= 1
                    elif t in ('do {', 'for (;;) {'):
                        return k

        def segue(n, visto):
            if n in visto or n >= len(saida):
                return set()
            visto.add(n)
            nv, t = saida[n]
            if nv == -1:
                return {t}
            if t.startswith('goto L_'):
                return {int(t[7:13], 16)}
            if t.startswith('return'):
                return set()
            if t == 'break;':
                return segue(par_de[laco_de(n)] + 1, visto)
            if t.startswith('switch'):
                return {int(x, 16) for _, u in saida[n:par_de[n]] if _ != -1 for x in re.findall(r'goto L_(\w{6})', u)}
            if t.startswith('if (') and t.endswith('{'):
                return segue(n + 1, visto) | segue((senao[n] if n in senao else par_de[n]) + 1, visto)
            if t.startswith('if (') and t.endswith(')'):
                return segue(n + 1, visto) | segue(n + 2, visto)
            if t == '} else {':
                return segue(par_de[pde[n]] + 1, visto) if pde[n] in par_de else set()
            if t.startswith('} while'):
                return segue(par_de[n] + 1, visto) | segue(n + 1, visto)
            if t == '}' and saida[par_de[n]][1].startswith('repete ('):
                return segue(par_de[n] + 1, visto) | segue(n + 1, visto)
            if t == '}' and saida[par_de[n]][1] == 'for (;;) {':
                return segue(par_de[n] + 1, visto)
            return segue(n + 1, visto)
        vistos = set()
        for n, (nv, b) in enumerate(saida):
            if nv == -1:
                vistos.add(b)
                if segue(n + 1, set()) != S[b]:
                    return 1
        return int(vistos != set(S))

    def gera(self, saida):
        # devolve valor quem tem o r0 usado depois da chamada; sem chamada direta (so por ponteiro), nao se sabe
        for f in self.p.funcoes.values():
            if not f.chamada_por:
                self.devolve.add(f.inicio)
            B, S, ent, sai = self._vida(f)
            for b, l in B.items():
                v = sai[b] - ({2} if l[-1][2].tipo == 'retorno' else set())
                for _, _, i in reversed(l):
                    if i.tipo == 'chamada' and 2 in v:
                        self.devolve.add(i.alvo)
                    u, d = self._uso(i)
                    v = (v - d) | u
        erros = 0
        with open(saida, 'w') as o:
            o.write(f'''/* EJEAS V6 PRO+ {self.p.versao}: pseudo-C gerado por scripts/6_decompilar.py. Nao compila.
   U8/U16/U32(x) = leitura ou escrita no endereco x; g_xxxxx = variavel global; local_/pilha_ = pilha;
   "repete (n)" = laco de hardware; op_xxx(...) = instrucao sem significado confirmado. */\n\n''')
            for f in self.p.funcoes.values():
                try:
                    o.write(self.funcao(f) + '\n')
                except RecursionError:
                    erros += 1
                    o.write(f'/* {f.nome}: falhou */\n\n')
        return erros


if __name__ == '__main__':
    p = Programa(sys.argv[1], sys.argv[2])
    d = Decompilador(p)
    e = d.gera(sys.argv[3])
    t = open(sys.argv[3]).read()
    fn = len(re.findall(r'^\}$', t, re.M))
    print(p.versao, 'funcoes', len(p.funcoes), 'geradas', fn, 'erros', e, 'fluxo divergente', d.divergentes, 'switches', len(d.tabelas), 'goto', len(re.findall(r'\bgoto L_', t)),
          'if', len(re.findall(r'\bif \(', t)), 'lacos', len(re.findall(r'\bdo \{|for \(;;\)|repete \(', t)), 'op_', len(re.findall(r'\bop[_(]', t)))
