"""Compara o decodificador com a listagem do kobjdump da Qualcomm, instrucao por instrucao.

Traduz o texto oficial para a notacao de kalimba.py e exige texto igual, alem de alvo e condicao dos saltos.
Uso: 11_comparar_oficial.py particoes versao app.lst [diferencas a mostrar]"""
import collections, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kalimba import BANCO2, COND as CONDICAO, R, decodificar, num
from programa import Programa

COND = {'EQ': '==', 'NE': '!=', 'C': '>=u', 'NC': '<u', 'NEG': 'neg', 'POS': 'pos', 'V': 'v', 'NV': 'nv', 'HI': '>u', 'LS': '<=u',
        'GE': '>=', 'LT': '<', 'GT': '>', 'LE': '<=', 'USERDEF': '?', None: 'sempre'}
MEM = {'M': 'u32', 'MBU': 'u8', 'MBS': 's8', 'MHU': 'u16', 'MHS': 's16', 'MB': 'u8', 'MH': 'u16'}
OP = {'AND': '&', 'OR': '|', 'XOR': '^', '+': '+', '-': '-', '*': '*'}
N = r'-?(?:0x[0-9a-f]+|\d+)'
s32 = lambda x: (x + 2**31) % 2**32 - 2**31


def valor(x, sinal=1):
    v = s32(int(x, 0) * sinal)
    return v


def reg(x):
    return {'Null': '0', 'rMACB': 'r15'}.get(x, x)


def soma(a, v):
    return f'{a} {"-" if v < 0 else "+"} {num(abs(v))}'


def mem(t):
    m = re.fullmatch(r'(M|MBU|MBS|MHU|MHS|MB|MH)\[(\w+)(?: ([+-]) ([\w-]+))?\]', t)
    tipo, a, sinal, b = m.groups()
    if re.fullmatch(N, a):
        return f'{MEM[tipo]}[{num(valor(a))}]'
    if b is None or b == 'Null':
        return f'{MEM[tipo]}[{reg(a)}]'
    if not re.fullmatch(N, b):
        return f'{MEM[tipo]}[{reg(a)} + {reg(b)}]' if a != 'Null' else f'{MEM[tipo]}[{reg(b)}]'
    v = valor(b, -1 if sinal == '-' else 1)
    if v < -2**30:
        return f'{MEM[tipo]}[{reg(a)} + {num(v & 0xFFFFFFFF)}]'
    return f'{MEM[tipo]}[{num(v)}]' if a == 'Null' else f'{MEM[tipo]}[{soma(reg(a), v)}]' if v else f'{MEM[tipo]}[{reg(a)}]'


def traduz(t):
    """Texto oficial -> conjunto de formas aceitas na nossa notacao; None = forma sem traducao."""
    m = re.fullmatch(r'if (\w+) (.*)', t)
    if m and not re.search(r'\b(jump|call|rts)\b', m[2]):
        r = traduz(m[2])
        return r and {f'se ({COND[m[1]]}) {x}' for x in r}
    if t == 'Null = Null + Null':
        return {'nada'}
    if t == 'Null = Null + Null, rMAC = M[I0,M0]':  # M0 e sempre 0
        return {'rMAC = u32[I0]'}
    if t == 'SP = SP + rMAC':
        return {'SP += rMAC'}
    if t in ('rts',):
        return {'retorna'}
    m = re.fullmatch(r'(pushm?) (.*)', t)
    if m and '<' in t:
        lista, sp = re.fullmatch(r'<(.*?)>(?:, SP = SP \+ (\S+))?', m[2]).groups()
        regs = lista.split(', ')
        if all(reg(x) in R[1:16] for x in regs) and not sp:
            return {'empilha ' + ', '.join(map(reg, regs))}
        return {f'salva registradores/{4 * len(regs) + int(sp or "0", 0)}'}
    if t.startswith('popm') or re.match(r'SP = SP - \S+, popm', t):
        regs = re.search(r'<(.*)>', t)[1].split(', ')
        return {'desempilha ' + ', '.join(map(reg, regs))} if 'FP' not in regs and all(reg(x) in R for x in regs) else {'restaura registradores'}
    m = re.fullmatch(r'push (\w+)(?: \+ (\S+))?', t)
    if m:
        if m[2] is None:
            return {f'empilha {reg(m[1])}'}
        v = valor(m[2])
        return {f'empilha {num(v)}'} if m[1] == 'Null' else {f'empilha {reg(m[1])} + {num(v)}'}
    m = re.fullmatch(r'pop (\w+)', t)
    if m:
        return {f'desempilha {reg(m[1])}', f'{m[1]} = desempilha'}
    m = re.fullmatch(rf'SP = SP \+ ({N})', t)
    if m:
        v = valor(m[1])
        return {f'SP {"-" if v < 0 else "+"}= {abs(v)}'}
    m = re.fullmatch(r'(call|jump) (r\w+)', t)
    if m:
        return {f'{"chama" if m[1] == "call" else "salta"} *{reg(m[2])}'}
    m = re.fullmatch(r'Div = (\w+) / (\w+)', t)
    if m:
        return {f'Div = {reg(m[1])} / {reg(m[2])}'}
    m = re.fullmatch(r'(M\w*\[.*?\]) = (\w+)', t)
    if m:
        return {f'{mem(m[1])} = {reg(m[2])}'}
    m = re.fullmatch(r'(M\[\w+\]) = (\w+) ([+-]) (\w+)', t)
    if m:
        return {f'{mem(m[1])} = {reg(m[2])} {m[3]} {reg(m[4])}'}
    m = re.fullmatch(r'(\w+) = (.*)', t)
    if not m:
        return None
    d, e = reg(m[1]), m[2]
    e = re.sub(r' \((int|m)\)$', '', e)
    if d not in R and d not in ('rFlags', 'SP', *BANCO2):
        return None
    if e in ('DivResult', 'DivRemainder'):
        return {f'{d} = Div' + ('.resto' if e != 'DivResult' else '')}
    m = re.fullmatch(r'(M\w*\[.*?\])', e)
    if m:
        return {f'{d} = {mem(e)}'} if d != '0' else {f'testa {mem(e)}'}
    m = re.fullmatch(r'SE(8|16) (\w+)', e)
    if m:
        return {f'{d} = (s{m[1]}){reg(m[2])}'}
    m = re.fullmatch(r'(?:rMAC \+ )?(\w+) \* (\w+) \((UU|US|SU|SS)\)', e)
    if m:
        return {f'rMAC {"+=" if e.startswith("rMAC + ") else "="} {reg(m[1])} * {reg(m[2])} ({m[3]})'}
    m = re.fullmatch(rf'(\S+(?: \+ {N}\])?) (AND|OR|XOR|[+*-]|LSHIFT|ASHIFT) (M\[.*\]|\S+)( \+ Carry| - Borrow)?( \(56bit\))?', e)
    if not m:
        return None
    a, op, b, resto, _ = m.groups()
    if a[0] == 'M':
        a = mem(a)
    if b[0] == 'M':
        b = mem(b)
    a, b = reg(a), reg(b)
    imm = re.fullmatch(N, b) and b != '0' or re.fullmatch(N, m[3])
    if re.fullmatch(N, a) and a != '0' or re.fullmatch(N, m[1]):
        v = valor(a)
        if op in ('LSHIFT', 'ASHIFT'):
            return {f'{d} = {num(v)} {"<<" if op[0] == "L" else "<<s"} {b}'}
        return {f'{d} = ~{b}' if v == -1 else f'{d} = {num(v)} - {b}'}
    if op in ('LSHIFT', 'ASHIFT'):
        if not imm:
            return {f'{d} = {a} {"<<" if op[0] == "L" else "<<s"} {b}'}
        v = valor(b)
        c = '<<' if v > 0 else '>>' + ('s' if op[0] == 'A' else '')
        return {f'{d} = {a} {c} {num(abs(v))}'}
    o = OP[op]
    if resto:
        return {f'{"testa " if d == "0" else d + " = "}{a} {o}c {b}'}
    if imm:
        v = valor(b)
        if o == '-':
            v = s32(-v)
        if o in '+-':
            if d == '0':
                return {f'compara {a}, {num(-v)}', f'compara {a}, {num(-v & 0xFFFFFFFF)}', f'testa {soma(a, v)}'}
            if a == '0':
                return {f'{d} = {num(v)}', f'{d} = {num(v & 0xFFFFFFFF)}'}
            if a == 'FP':
                return {f'{d} = &FP[{num(v)}]', f'{d} = {soma("FP", v)}', f'{d} = FP + {num(v)}'}
            if v == 0:
                return {f'{d} = {a}', f'{d} = {a} + 0', f'{d} = {a} - 0'}
            return {f'{d} = {soma(a, v)}', f'{d} = {a} + {num(v)}', f'{d} = {a} + {num(v & 0xFFFFFFFF)}'}
        if d == '0':
            return {f'testa {a} {o} {num(v)}', f'testa {a} {o} {num(v & 0xFFFFFFFF)}'}
        if a == '0':
            return {f'{d} = {num(v)}'} if o in '|^' else {f'{d} = 0'}
        return {f'{d} = {a} {o} {num(v)}', f'{d} = {a} {o} {num(v & 0xFFFFFFFF)}', f'{d} = {a} {o} {v}'}
    if d == '0':
        return {f'compara {a}, {b}'} if o == '-' else {f'testa {a} {o} {b}', f'testa {b} {o} {a}'}
    if b == '0' and o in '+-|^':
        return {f'{d} = {a}'}
    if a == '0' and o in '+|^':
        return {f'{d} = {b}'}
    if a == '0' and o == '-':
        return {f'{d} = -{b}'}
    return {f'{d} = {a} {o} {b}'} | ({f'{d} = {b} {o} {a}'} if o in '+&|^*' else set())


PARTES = {'2': 'alta', '1': 'meio', '12': 'meio', '0': 'baixa'}


def acumulador(t):
    """Texto oficial -> o que Ins.extra['acc'] tem de dizer."""
    m = re.fullmatch(r'rMAC(B?)(\d+) = (.*)', t)
    if m:
        c = m[1] == 'B', ('alta', 'meio', 'baixa').index(PARTES[m[2]])
        if m[3][0] == 'M':
            return ('le', *c, mem(m[3]))
        return ('poe', *c, R.index(reg(re.fullmatch(r'(\w+) LSHIFT 0', m[3])[1])))
    m = re.fullmatch(r'(M\[.*\]) = rMAC(B?)(\d+)', t)
    if m:
        return ('grava', m[2] == 'B', ('alta', 'meio', 'baixa').index(PARTES[m[3]]), mem(m[1]))
    m = re.fullmatch(r'rMAC = (\w+) LSHIFT 0 \(LO\)', t)
    if m:
        return ('inteiro', 0, 2, R.index(reg(m[1])))
    m = re.fullmatch(r'(\w+) = (\w+) ([LA])SHIFT (\S+)(?: \(\w+\))?', t)
    return m and ('desloca', R.index(reg(m[1])), R.index(reg(m[2])), int(m[4], 0), m[3] == 'A')


p, lst = Programa(sys.argv[1], sys.argv[2]), {}
for l in open(sys.argv[3], errors='replace'):
    m = re.match(r'\s*([0-9a-f]+):\t([0-9a-f ]+?)\s*\t(.*?);?$', l.rstrip('\r\n'))
    if m:
        lst[int(m[1], 16)] = len(m[2].split()), m[3]
cont, dif = collections.Counter(), []
for pc, w, _ in p.ins:
    i, (n, t) = decodificar(w, pc), lst.get(pc, (0, 'fora da listagem'))
    m = re.fullmatch(r'(?:if (\w+) )?(jump|call|do) (?:\(m\) )?0x([0-9a-f]+)', t)
    r = re.fullmatch(r'if (\w+) (rts|call (r\w+))', t)
    if n != 2 * len(w):
        ok = False
    elif not i.certo:
        ok = None
    elif m:
        cond, c = COND[m[1]], i.extra.get('cond')
        ok = i.alvo == int(m[3], 16) and i.tipo == {'jump': 'salto', 'call': 'chamada', 'do': 'laco'}[m[2]] and (
            (i.cond if m[2] == 'jump' else 'sempre' if c is None else CONDICAO[c]) == cond)
    elif r:
        ok = i.tipo == 'retorno_se' and i.cond == COND[r[1]] if r[2] == 'rts' else (
            i.txt == f'chama *{reg(r[3])}' and CONDICAO[i.extra['cond']] == COND[r[1]])
    else:
        txt = i.txt + (f"/{i.extra['pilha']}" if i.txt == 'salva registradores' else '')
        ok = i.extra['acc'] == acumulador(t) if 'acc' in i.extra else txt in (traduz(t) or ())
    cont['iguais' if ok else 'sem traducao nossa' if ok is None else 'DIFERENTES'] += 1
    if ok is False:
        dif.append((pc, t, i.txt or f'{i.tipo} {i.alvo and hex(i.alvo)} {i.cond}'))
print(p.versao, 'contra o kobjdump:', dict(cont), 'de', len(p.ins))
formas = collections.defaultdict(list)
for pc, t, n in dif:
    formas[re.sub(r'\b(r\d+|rMAC|rLink)\b', 'R', re.sub(N, '#', t))].append((hex(pc), t, n))
for f, l in sorted(formas.items(), key=lambda q: -len(q[1]))[:int(sys.argv[4]) if len(sys.argv) > 4 else 10]:
    print('  ', len(l), l[0])
sys.exit(bool(dif))
