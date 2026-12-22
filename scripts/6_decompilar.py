"""Gera C compilavel de todas as funcoes. Uso: 6_decompilar.py particoes 1.7.0 saida.c"""
import collections, json, os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from em_c import EmC
from kalimba import COND, FLASH, R, muda_flags, num
from programa import Programa

REG = re.compile(r'\b(rMAC|MACB|MAC|carry2|carry|rLink|r1[05]|r\d)\b')
PERDE = {1, 2, 3, 4, 5, 15, 16, 17, 18, 19}  # registradores que uma chamada pode mudar
ALLOCA = 1 << 28  # marca pilha de tamanho variavel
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




class Decompilador:
    def __init__(self, p, teste=False):
        self.p, self.em = p, EmC(p.texto, teste)
        self.em.ids = {f.nome: a for a, f in p.funcoes.items()}
        self.args, self.tabelas, self.divergentes, self.salvo = {}, {}, 0, None
        self.usa_resto = False
        self.lacos_soltos, self.emendas, self.pilha_ruim = [], [], set()
        for f in p.funcoes.values():
            self._tabelas(f)
            for _, _, i in f.ins:
                if i.tipo == 'chama_reg':
                    i.extra['args'] = 0
        self._interfaces()
        self._args_por_ponteiro()
        self.args = {}
        self._interfaces()

    def _args_por_ponteiro(self):
        """Chamada por ponteiro nao diz quantos argumentos tem: passa todo r0-r3 com valor definido
        em todos os caminhos ate ela (uma chamada no meio apaga r1-r3)."""
        F = self.p.funcoes
        fluxo = {a: self._blocos(f) for a, f in F.items()}
        todos = frozenset(range(2, 6))
        entra = {a: todos for a in F}
        while True:
            chega = collections.defaultdict(lambda: todos)
            for a, (B, S) in fluxo.items():
                ini = {b: todos for b in B}
                ini[a] = entra[a]
                fila = sorted(B, reverse=True)
                while fila:
                    b = fila.pop()
                    v = self._define(B[b], ini[b])
                    for s in S[b]:
                        if ini[s] & v != ini[s]:
                            ini[s] &= v
                            fila.append(s)
                for b, l in B.items():
                    self._define(l, ini[b], chega)
            novo = {a: (chega[a] if f.chamada_por else todos) | set(range(2, 2 + self.args.get(a, 0))) for a, f in F.items()}
            if novo == entra:
                return
            entra = novo

    @staticmethod
    def _define(ins, v, chega=None):
        for _, _, i in ins:
            if i.tipo in ('chamada', 'chama_reg'):
                if chega is not None and i.tipo == 'chamada':
                    chega[i.alvo] &= v
                elif chega is not None:
                    i.extra['args'] = next((k for k in range(4) if k + 2 not in v), 4)
                v = v if 'cond' in i.extra else frozenset({2})
            elif 'cond' not in i.extra:
                v = v | (set(i.dst) & {2, 3, 4, 5})
        return v

    def _interfaces(self):
        """Descobre parametros e valores devolvidos: registradores usados depois das chamadas."""
        F = self.p.funcoes
        d = self.p.dados[self.p.fim_codigo + 3 & ~3:]
        ponteiros = {v - 1 for v in struct.unpack(f'<{len(d) // 4}I', d[:len(d) // 4 * 4]) if v & 1}
        for f in F.values():
            for _, _, i in f.ins:
                m = re.search(r'= (0x\w+)$', i.txt)
                if m and int(m.group(1), 16) & 1:
                    ponteiros.add(int(m.group(1), 16) - 1)
        # quem pode ser chamado por ponteiro devolve r0, por garantia
        self.saem = {a: {2} if a in ponteiros or not f.chamada_por else set() for a, f in F.items()}
        fila = set(F)
        while fila:
            chamadores = set()
            for a in sorted(fila):
                B, S, ent, sai = self._vida(F[a])
                for b, l in B.items():
                    v = set(sai[b])
                    for _, _, i in reversed(l):
                        if i.tipo == 'chamada' and i.alvo in F and v & {1, 2, 3, 4, 5} - self.saem[i.alvo]:
                            self.saem[i.alvo] |= v & {1, 2, 3, 4, 5}
                            chamadores.add(i.alvo)
                        u, x = self._uso(i)
                        v = (v - x) | u
                n = self._vivos(ent[a])
                if n > self.args.get(a, 0):
                    self.args[a] = n
                    chamadores |= F[a].chamada_por | {a}
            fila = chamadores

    def _tabelas(self, f):
        for n, (pc, w, i) in enumerate(f.ins):
            if i.tipo != 'salta_reg':
                continue
            alvos = self.p.tabela(f, n)
            if alvos:
                self.tabelas[pc] = alvos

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
            if t[0] in cortes and t[0] not in B:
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
        return g.nome if g else 'copia' if alvo == 0xC else f'func_{alvo:06x}'

    def _uso(self, i):
        if i.tipo in ('chamada', 'chama_reg'):
            n = self.n_args(i)
            src = set(i.src) if i.tipo == 'chama_reg' else set()
            return (src - {2, 3} | {ID[r] for r in REG.findall(i.txt)} | set(range(2, 2 + n)),
                    set() if 'cond' in i.extra else PERDE)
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
                    v = v | self.saem[f.inicio]
                sai[b] = set(v)
                for _, _, i in reversed(B[b]):
                    u, d = self._uso(i)
                    v = (v - d) | u
                if v != ent[b]:
                    ent[b], muda = v, True
        return B, S, ent, sai

    @staticmethod
    def _vivos(ent):
        v = ent & {2, 3, 4, 5}
        return max(v) - 1 if v else 0

    @staticmethod
    def _sp(i, d, salvo=None):
        """Altura da pilha (SP - FP) depois da instrucao."""
        t = i.txt
        if i.tipo == 'prologo':
            return d + i.extra['pilha']
        if t.startswith('empilha '):
            return d + 4 * (t.count(',') + 1)
        m = re.match(r'SP ([+-])= (\d+)$', t)
        if m:
            return d + int(m.group(2)) * (1 if m.group(1) == '+' else -1)
        if t == 'SP += rMAC':
            return d + ALLOCA
        if t == 'SP = desempilha':
            return salvo
        return d

    def _alturas(self, f, B, S):
        alt, fila, self.salvo = {f.inicio: 0}, [f.inicio], None
        while fila:
            b = fila.pop()
            d = alt[b]
            for _, _, i in B[b]:
                if i.txt == 'r8 = SP':
                    self.salvo = d
                d = self._sp(i, d, self.salvo)
            for s in S[b]:
                if s not in alt:
                    alt[s] = d
                    fila.append(s)
                elif alt[s] != d and B[s][0][2].tipo not in ('epilogo', 'retorno'):
                    self.pilha_ruim.add(f.inicio)
        return alt

    def _troca(self, e, val):
        return REG.sub(lambda m: par(val[m.group()]) if m.group() in val else m.group(), e)

    def _bloco(self, ins, vivos, flag_fora=False, altura=0):
        """Junta expressoes de uso unico. Devolve linhas, comparacao valida no fim e valor de retorno.

        `val` guarda definicoes ainda nao escritas. Regra: antes de mudar um registrador ou a memoria,
        tudo que cita o valor antigo e escrito (`solta`). Assim cada texto vale no ponto em que aparece.
        """
        usa_flag, _ = self._flags(ins, flag_fora)
        linhas, val, pilha, flag, ntemp, div_lido = [], {}, [], None, 0, False
        fim = ins[-1][2]
        D = E = altura  # altura da pilha no aparelho e no C (as chamadas do C ja desempilham)

        def acerta(d):
            nonlocal E
            if E != d:
                linhas.append(f"SP {'+' if d > E else '-'}= {abs(d - E)};")
                E = d

        def poe_pilha():
            nonlocal E, pilha
            if pilha:
                acerta(D - 4 * len(pilha))
                linhas.extend(f'empilha({q});' for q in pilha)
                E, pilha = D, []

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
            return q + (0 if ID[r] not in vivos else 1 if fim.tipo == 'retorno' else 2)

        def cita(e, r):
            return re.search(rf'\b{re.escape(r)}\b', e)

        def escreve(r):
            e = val.pop(r)
            if e != r:
                linhas.append(f'{r} = {e};')
            if r == 'Div' and self.usa_resto:
                linhas.append(f'Div_resto = {partes[0]} % {partes[1]};')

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

        def sinal(r, e):
            return f'acc_sinal({e})' if r in ('MAC', 'MACB') else e

        for n, (pc, w, i) in enumerate(ins):
            t = i.txt
            if i.tipo == 'prologo':
                D = E = D + i.extra['pilha']
                continue
            if t.startswith('SP '):
                poe_pilha()
                if t in ('SP += rMAC', 'SP = desempilha'):
                    if '+' in t:
                        acerta(D)
                    x, = le_tudo(['rMAC' if '+' in t else 'r8'], n)
                    linhas.append(f"SP {'+' if '+' in t else ''}= {x};")
                    D = E = self._sp(i, D, self.salvo)
                else:
                    D = self._sp(i, D)
                continue
            if i.tipo in ('epilogo', 'laco', 'salto', 'retorno', 'salta_reg') or t == 'nada':
                continue
            if i.tipo == 'cmp' and 'cond' not in i.extra:
                x = le_tudo(i.extra['cmp'], n)
                flag = tuple(x) if usa_flag[n] else None
                continue
            if t.startswith('rFlags = '):
                x, = le_tudo([t[9:]], n)
                linhas.append(f'rFlags = {x};')
                continue
            if t.startswith('empilha ') and i.certo:
                pilha += le_tudo(t[8:].split(', '), n)
                D = self._sp(i, D)
                continue
            if i.tipo == 'cmp' and i.extra['cond'] == 0 and flag:  # so compara se ja era igual: a == b && c == d
                x = le_tudo(i.extra['cmp'], n)
                difere = lambda a, b: par(a) if b == '0' else f'({par(a)} ^ {par(b)})'
                flag = (f'{difere(*flag)} | {difere(*x)}', '0')
                continue
            if i.tipo == 'chamada' and i.alvo not in self.p.funcoes and i.alvo != 0xC:
                linhas.append(f'NAO_TRADUZIDA(chamada {i.alvo:06x});')
                continue
            if i.tipo in ('chamada', 'chama_reg'):
                regs = [R[k] for k in range(2, 2 + self.n_args(i))]
                nome = [t.split('*')[1]] if i.tipo == 'chama_reg' else []
                x = le_tudo(regs + nome, n)
                acerta(D - 4 * len(pilha))
                a = '@, '.join(x[:len(regs)]) + ('@;' + '@, '.join(pilha[::-1]) if pilha else '')
                nome = f'(*{par(x[-1])})' if nome else self.nome_de(i.alvo)
                pilha = []
                val.pop('Div', None)
                cond = i.extra.get('cond')
                volta = usos('r0', n + 1) > 0
                if cond is None:
                    for k in PERDE:
                        val.pop(R[k], None)
                fl = flag or ('CONDICAO_DESCONHECIDA', '0')
                solta(lambda e: memoria(e) or cond is not None or any(cita(e, R[k]) for k in PERDE), n - 1)
                ch = f'{nome}@({a})'
                ch = f'r0 = {ch};' if volta else f'{ch};'
                linhas.append(ch if cond is None else 'if (@%s@%s@%s@) %s' % (COND[cond], *fl, ch))
                linhas.extend(f'{R[k]} = ret_{R[k]};' for k in (1, 3, 4, 5) if cond is None and usos(R[k], n + 1))
                flag = None
                continue
            m = re.match(r'(?:se \((.+?)\) )?(\w+\[.*?\]|\S+) (\+?=) (.*)', t)
            if not m or i.tipo == 'cmp' or m.group(2) == '0' or not i.certo:
                for r in list(val):
                    escreve(r)
                for r in i.dst:
                    define(R[r], n)
                linhas.append(f'NAO_TRADUZIDA({t});')
                if i.tipo == 'cmp' or muda_flags(i):
                    flag = None
                continue
            cond, esq, op, dire = m.groups()
            if dire == 'SP':  # endereco do topo: argumento passado por copia
                poe_pilha()
                dire = f'&FP[{num(D)}]'
            if cond or op == '+=':
                if esq in val:
                    escreve(esq)
                x, = le_tudo([dire], n)
                solta(lambda e: cita(e, esq), n if cond else n - 1)
                fl = flag or ('CONDICAO_DESCONHECIDA', '0')
                linhas.append(('if (@%s@%s@%s@) ' % (cond, *fl) if cond else '') + f'{esq} {op} {x};')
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
                if usa_flag[n] and not re.fullmatch(r'\w+', x):
                    linhas.append(f'cmp_a = {x};')
                    x = 'cmp_a'
                solta(memoria, n - 1)
                linhas.append(f'{e} = {x};')
                flag = (x, '0') if usa_flag[n] else None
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
                    flag = (sinal(esq, x), '0')
                continue
            val[esq] = x
            if seta:
                flag = None
                if usa_flag[n]:
                    if x != esq:
                        escreve(esq)
                    flag = (sinal(esq, esq), '0')
        ret = None
        if fim.tipo == 'retorno':
            for k in sorted(vivos & {1, 3, 4, 5}):
                linhas.append(f'ret_{R[k]} = {val.pop(R[k], R[k])};')
            ret = val.pop('r0', 'r0') if 2 in vivos else None
        elif fim.tipo == 'laco':
            ret = val.get('r10', 'r10') if 12 not in vivos or CONST.fullmatch(val.get('r10', '')) else 'r10'
            if 12 not in vivos:
                val.pop('r10', None)
        elif fim.tipo == 'salta_reg':
            r = fim.txt.split('*')[1]
            ret = val.pop(r, r)
            if ID[r] in vivos and ret != r:  # o destino do salto continua no registrador e pode ser lido depois
                if cita(ret, r) or memoria(ret):
                    q = re.fullmatch(r'u32\[(.*) \+ (0x78\w+)\]', ret)
                    if q:
                        linhas.append(f'indice = {q.group(1)};')
                        ret = f'u32[indice + {q.group(2)}]'
                linhas.append(f'{r} = {ret};')
                ret = ret if 'indice' in ret else r
        poe_pilha()
        for r in list(val):
            if fim.tipo != 'retorno' and (not div_lido if r == 'Div' else ID[r] in vivos):
                escreve(r)
        if fim.tipo not in ('retorno', 'salta_reg'):
            acerta(D)
        return linhas, flag, ret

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
        self.usa_resto = any('Div.resto' in i.txt for _, _, i in f.ins)
        fora = self._flags_fora(B, S)
        alt = self._alturas(f, B, S)
        for b in ordem:
            l, conds[b], rets[b] = self._bloco(B[b], sai[b], fora[b], alt.get(b, 0))
            cod[b], fim[b] = [self.em.linha(x) for x in l], B[b][-1]
        self._herda(B, S, conds)
        cond = self.em.condicao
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
            if alvo not in pos and alvo in self.p.funcoes:  # salto com condicao para outra funcao = chamada e retorno
                c = self.chama_c(self.p.funcoes[alvo], f)
                saida.append((nivel, c if c.startswith('return') else f'{{ {c} return; }}'))
                return
            if alvo not in pos:
                raise ValueError(f'salto para fora da funcao: {alvo:06x}')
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
                        saida.append((nivel, '}' if i.cond == 'sempre' else f'}} while ({cond(conds[ordem[j]], i.cond)});'))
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
                    saida.append((nivel, f'return {self.em.c(rets[b])};' if rets[b] else 'return;'))
                elif i.tipo == 'salta_reg':
                    tab = self.tabelas.get(pc)
                    if tab:
                        idx = re.fullmatch(r'u32\[(.*) \+ 0x78\w+\]', rets[b])
                        q = idx and re.fullmatch(r'\(?(\w+|\(.*\)) << 2\)?', idx.group(1))
                        x = q.group(1) if q else f'{par(idx.group(1))} >> 2' if idx else rets[b]
                        saida.append((nivel, f"switch ({self.em.c(x)}) {{  /* tabela */"))
                        for a in dict.fromkeys(tab):
                            c = ' '.join(f'case {k}:' for k, x in enumerate(tab) if x == a) if idx else f'case {a + 1:#x}:'
                            rotulos.add(a)
                            saida.append((nivel + 1, f'{c} goto L_{a:06x};'))
                        saida.append((nivel + 1, 'default: NAO_TRADUZIDA("indice fora da tabela");'))
                        saida.append((nivel, '}'))
                    else:
                        saida.append((nivel, f"return CHAMA({self.em.c(rets[b])}, r0, r1, r2, r3);"))
                elif i.tipo == 'laco':
                    k = pos.get(i.alvo)
                    if k and n < k <= hi and not externo(n + 1, k, n, k):
                        saida.append((nivel, f'repete ({self.em.c(rets[b])}) {{'))
                        emite(n + 1, k, nivel + 1, i.alvo, lacos)
                        saida.append((nivel, '}'))
                        n = k
                        continue
                    self.lacos_soltos.append((f.inicio, pc))
                    saida.append((nivel, 'NAO_TRADUZIDA("laco entrelacado");'))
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
                        saida.append((nivel, f'if ({cond(conds[b], i.cond, True)}) {{'))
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
                    saida.append((nivel, f'if ({cond(conds[b], i.cond)})'))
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
        ult = fim[ordem[-1]][2]
        morto = all(i.txt == 'nada' for _, _, i in B[ordem[-1]])
        if not morto and ult.tipo not in ('retorno', 'salta_reg') and not (ult.tipo == 'salto' and ult.cond == 'sempre'):
            g = self.p.funcoes.get(f.fim)  # segue direto para a funcao seguinte
            self.emendas.append(f.inicio)
            saida.append((1, self.chama_c(g, f) if g else 'NAO_TRADUZIDA("fim do codigo");'))
        out, linhas = [], []
        for nv, t in saida:
            if nv != -1:
                linhas.append('    ' * nv + t)
            elif t in rotulos:
                linhas.append(f'L_{t:06x}:;')
        corpo = '\n'.join(linhas)
        nomes = set(re.findall(r'\b(rMAC|MACB?|carry2?|rLink|r1[05]|r\d|arg\d+|cmp_[ab]|indice|Div|Div_resto)\b', corpo))
        n = self.args.get(f.inicio, 0)
        nomes -= {f'r{k}' for k in range(n)}
        ini = []
        for tipo, k in (('u32', sorted(nomes - {'MAC', 'MACB'})), ('acc', sorted(nomes & {'MAC', 'MACB'}))):
            if k:
                ini.append(f"    {tipo} {', '.join(x + ' = 0' for x in k)};")
        if self.em.teste or re.search(r'\b(FP|local_\w+|pilha_\w+|EMPILHA|SP)\b', corpo):
            q = 0
            for _, _, i in f.ins:
                if i.tipo != 'prologo':
                    break
                q += i.extra['pilha']
            ini.append('    u32 FP = SP;')
            if q:
                ini.append(f'    SP += {q};')
            corpo = re.sub(r'^( *)return\b(.*)', self._volta_pilha, corpo, flags=re.M)
            if not re.search(r'\breturn\b[^\n]*$', corpo):
                corpo += '\n    SP = FP;'
        quem = sorted(f.chamada_por)
        out = [f"/* {f.inicio:06x}, {f.fim - f.inicio} bytes" + (f"; chamada por {', '.join(self.p.funcoes[q].nome for q in quem[:6])}"
               + (f' e mais {len(quem) - 6}' if len(quem) > 6 else '') if quem else '') + ' */', self.cabecalho(f) + ' {']
        return '\n'.join(out + ini + [corpo, '}\n'])

    @staticmethod
    def _volta_pilha(m):
        # o valor devolvido pode ler a pilha ou chamar outra funcao: so solta a pilha depois
        e, v = m.groups()
        return f'{e}SP = FP;\n{e}return{v}'

    def cabecalho(self, f):
        n = self.args.get(f.inicio, 0)
        return f"{'u32' if 2 in self.saem[f.inicio] else 'void'} {f.nome}({', '.join('u32 r%d' % k for k in range(n)) or 'void'})"

    def chama_c(self, g, f):
        a = f"{g.nome}({', '.join('r%d' % k for k in range(self.args.get(g.inicio, 0)))})"
        return f'return {a};' if 2 in self.saem[g.inicio] & self.saem[f.inicio] else f'{a};'

    @staticmethod
    def _confere(saida, S):
        """Refaz o fluxo lendo o C pronto e compara com os saltos originais."""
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
        F = self.p.funcoes.values()
        corpo = [self.funcao(f) for f in F]
        tudo = '\n'.join(corpo)
        so = lambda prefixo: sorted({int(x, 16) for x in re.findall(rf'\b{prefixo}_([0-9a-f]+)\b', tudo)})
        with open(saida, 'w') as o:
            o.write(f'''/* EJEAS V6 PRO+ {self.p.versao}: C gerado por scripts/6_decompilar.py a partir do firmware.
   Compila com gcc junto de scripts/pc (ver README). Nao e o codigo-fonte original.
   U8/S16/U32(x) = leitura no endereco x; W8/W16/U32(x) = v = escrita; g_xxxxx = variavel global;
   local_xx = FP + xx e pilha_xx = FP - xx (argumento recebido pela pilha);
   repete (n) = laco de hardware; NAO_TRADUZIDA = instrucao sem significado confirmado. */
#include "kalimba.h"

''')
            o.writelines(f'#define g_{a:x} U32({a:#x})\n' for a in so('g'))
            o.writelines(f'#define local_{a:x} U32(FP + {a:#x})\n' for a in so('local'))
            o.writelines(f'#define pilha_{a:x} U32(FP - {a:#x})\n' for a in so('pilha'))
            o.write('\n' + ''.join(f'{self.cabecalho(f)};\n' for f in F) + '\n' + tudo)
            o.write('\nconst entrada_t FUNCOES[] = {\n    {0x00000c, (funcao_t)copia},\n')
            o.writelines(f'    {{{f.inicio:#08x}, (funcao_t){f.nome}}},\n' for f in F)
            o.write('};\nconst u32 N_FUNCOES = sizeof FUNCOES / sizeof *FUNCOES;\n')


if __name__ == '__main__':
    p = Programa(sys.argv[1], sys.argv[2])
    d = Decompilador(p)
    d.gera(sys.argv[3])
    t = open(sys.argv[3]).read()
    c = lambda x: len(re.findall(x, t))
    print(p.versao, 'funcoes', len(p.funcoes), 'fluxo divergente', d.divergentes, 'switches', len(d.tabelas),
          'goto', c(r'\bgoto L_'), 'if', c(r'\bif \('), 'lacos', c(r'\bdo \{|for \(;;\)|repete \('),
          'nao traduzidas', c(r'NAO_TRADUZIDA\("(?!indice)'), 'condicao desconhecida', c('CONDICAO_DESC') - 0,
          'lacos entrelacados', len(d.lacos_soltos), 'emendas', len(d.emendas), 'pilha incoerente', len(d.pilha_ruim))
