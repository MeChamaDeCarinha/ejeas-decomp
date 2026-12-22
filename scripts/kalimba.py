"""Decodificador das instrucoes Kalimba (modo de 16 bits com prefixos) deduzido do firmware do V6 PRO+.

decodificar(palavras, pc) -> Ins. Enderecos sao em bytes, relativos ao inicio da particao 9.
Instrucoes ainda sem significado confirmado viram op_XXX(...) com certo=False.
"""
from dataclasses import dataclass, field

R = ['0', 'rMAC', 'r0', 'r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7', 'r8', 'r9', 'r10', 'rLink', 'FP', 'r15']
TIPO = ['s8', 'u8', 's16', 'u16', 'u32', 'u8', 'u16', 'u32']  # 0-4 leitura, 5-7 escrita
TAM = [1, 1, 2, 2, 4, 1, 2, 4]
FLASH = 0x78000000
# condicoes do salto longo (4 bits) e do curto (3 bits)
COND = ['==', '!=', '>=u', '<u', 'neg', 'pos', 'v', 'nv', '>u', '<=u', '>=', '<', '>', '<=', '?', 'sempre']
CURTA = ['==', '!=', '<u', '>=u', '<', '>', '<=', 'sempre']
# 16 valores de deslocamento curto; os marcados em INCERTO nao foram confirmados
DESLOC = [1, 2, 3, 4, 5, 6, 7, 8, 12, 14, 16, 20, 22, 24, 31, 32]
INCERTO_DESLOC = set()


@dataclass
class Ins:
    txt: str
    dst: tuple = ()
    src: tuple = ()
    tipo: str = 'op'  # op, cmp, salto, chamada, retorno, salta_reg, chama_reg
    alvo: int = None
    cond: str = None
    ptr: int = None
    certo: bool = True
    extra: dict = field(default_factory=dict)


def sx(v, b):
    return v - (1 << b) if v >> (b - 1) & 1 else v


def num(v):
    return ('-' if v < 0 else '') + (hex(abs(v)) if abs(v) > 9 else str(abs(v)))


def mascara(k):
    """Tabela de constantes de AND/OR curtos: pares sao mascaras, impares sao bits isolados."""
    return (1 << (k // 2 + 1)) - 1 if k % 2 == 0 else 1 << (k // 2 + 1)


def _mem(op, a, desl, c, ind=0):
    """Acesso a memoria em a + desl, ou em a + registrador `ind`."""
    if ind:
        end = f'{R[a]} + {R[ind]}' if a else R[ind]
    elif a:
        end = R[a] + ('' if not desl else f" {'-' if desl < 0 else '+'} {num(abs(desl))}")
    else:
        end = num(desl)
    m = f'{TIPO[op]}[{end}]'
    if op >= 5:
        return Ins(f'{m} = {R[c]}', (), (a, c, ind))
    if c == 0:
        return Ins(f'testa {m}', (), (a, ind), 'cmp', extra={'cmp': (m, '0')})
    return Ins(f'{R[c]} = {m}', (c,), (a, ind))


def _bin(c, a, op, b, imm=False):
    bt = num(b) if imm else R[b]
    src = (a,) if imm else (a, b)
    if c == 0:
        if op == '-':
            return Ins(f'compara {R[a]}, {bt}', (), src, 'cmp', extra={'cmp': (R[a], bt)})
        return Ins(f'testa {R[a]} {op} {bt}', (), src, 'cmp', extra={'cmp': (f'({R[a]} {op} {bt})', '0')})
    if a == 0 and op in '+-':
        return Ins(f"{R[c]} = {'-' if op == '-' and bt != '0' else ''}{bt}", (c,), src)
    if not imm and b == 0 and op in ('+', '-', '|'):
        return Ins(f'{R[c]} = {R[a]}', (c,), src)
    return Ins(f'{R[c]} = {R[a]} {op} {bt}', (c,), src)


def _salto(alvo, cond):
    return Ins('', (), (), 'salto', alvo, cond)


def _curta(x, pc):
    a, c, b, topo = x >> 3 & 7, x & 7, x >> 6 & 7, x >> 12
    k4 = x >> 6 & 15
    if topo == 0:
        o = x >> 9
        if o == 0:
            return Ins('nada') if x == 0 else _bin(c, a, '+', b)
        if o == 2:
            return _bin(c, a, '-', b)
        if o == 4:
            if b == 0:
                return Ins(f'{R[c]} = (s8){R[a]}', (c,), (a,))
            if b == 1:
                return Ins(f'{R[c]} = {R[a + 8]}', (c,), (a + 8,))
            if b == 4:
                return Ins(f'{R[c + 8]} = {R[a]}', (c + 8,), (a,))
            if b == 5:
                return Ins(f'{R[c + 8]} = {R[a + 8]}', (c + 8,), (a + 8,))
        if o == 6:
            if b == 0:
                return Ins(f'{R[c]} = (s16){R[a]}', (c,), (a,))
            if b == 1:
                return _bin(c, a + 8, '+', c)
            if b == 4:
                return _bin(c + 8, c + 8, '+', a)
            if b == 5:
                return _bin(c + 8, c + 8, '+', a + 8)
        if o in (1, 3):
            return _bin(c, a, '+c' if o == 1 else '-c', b)
        return None
    if topo == 1:
        if 0x1C00 < x < 0x1C40:
            regs = tuple(range(a, a + c)) if c else (a + 6,)
            return Ins('empilha ' + ', '.join(R[k] for k in regs), (), regs)
        if x >= 0x1C00:
            return Ins('salva registradores', (), (), 'prologo')
        if a == 0:  # endereco de variavel local
            return Ins(f'{R[c]} = &FP[{num((x >> 6 & 0x3F) * 4)}]', (c,), (14,))
        return _bin(c, a, ['&', '|', '^', '<<', '>>', '*'][x >> 9 & 7], b)
    if topo in (2, 3):
        return _bin(c, a, '-' if x >> 10 & 1 else '+', (x >> 11 & 3) << 4 | k4, True)
    if topo == 4:
        if x >> 9 == 0x27:
            return Ins('', (2, 3), (), 'chamada', pc + sx(x & 0x1FF, 9) * 2)
        if x < 0x4800:
            k = x >> 6 & 0x1F
            return Ins(f'{R[c]} = {R[a]} * {k}', (c,), (a,)) if c else None
        if x >> 8 == 0x4C:
            g = x >> 6 & 3
            if g == 1:
                n = sx(x & 0x3F, 6) * 4
                return Ins(f"SP {'-' if n < 0 else '+'}= {abs(n)}")
            if g == 2:
                return Ins(f'Div = {R[c]} / {R[a]}', (), (a, c))
            if g == 0:
                return Ins('', (), (12,), 'laco', pc + (x & 0x3F) * 2)
            if a == 0:
                return Ins(f'{R[c]} = Div', (c,), ())
            if a == 1:
                return Ins(f'{R[c]} = Div.resto', (c,), ())
            if a == 2:
                return Ins(f'chama *{R[c]}', (2, 3), (c,), 'chama_reg')
            if a == 3:
                return Ins('retorna', (), (), 'retorno') if c == 0 else Ins(f'salta *{R[c]}', (), (c,), 'salta_reg')
        if 0x4800 <= x < 0x4C00:
            return Ins('restaura registradores', (), (), 'epilogo')
        return None
    if topo == 5:
        if a == 0 and x & 0xC00 != 0xC00:
            return Ins(f'{R[c]} = &FP[{num((64 + (x >> 6 & 63)) * 4)}]', (c,), ())
        op = '>>s' if x & 0x800 else '<<' if x & 0x400 else '>>'
        if x & 0xC00 == 0xC00:
            return None
        i = _bin(c, a, op, DESLOC[k4], True)
        i.certo = k4 not in INCERTO_DESLOC
        return i
    if topo == 6:
        return _salto(pc + sx(x & 0x1FF, 9) * 2, CURTA[x >> 9 & 7])
    if topo == 7:
        k, g = x >> 3 & 31, x >> 8 & 15
        if g == 1:
            return Ins(f'{R[c + 8]} = {num(k)}', (c + 8,), ())
        if g == 5:
            return _bin(c + 8, c + 8, '+', k, True)
        if g in (12, 13):
            c += 8 * (g & 1)
            return _bin(c, c, '-', 32 - k, True)
        return None
    if topo == 12:
        k = k4 | (x >> 10 & 1) << 4
        certo = k not in (24, 27)
        v = {26: 0xFFFF, 28: 0xFFFFF, 29: 0x7FF00000, 30: 0x7FFFFFFF, 31: 0x80000000}.get(k) or mascara(k)
        i = _bin(c, a, '|' if x >> 11 & 1 else '&', v, True)
        i.certo = certo
        return i
    if topo == 13:
        op = x >> 9 & 7
        return _mem(op, 14, sx(x >> 3 & 0x3F, 6) * TAM[op], c)
    op = x >> 9 & 7
    if topo == 14:
        return _mem(op, a, 0, c, x >> 6 & 7)
    return _mem(op, a, ((x >> 12 & 3) << 3 | x >> 6 & 7) * TAM[op], c)


def _longa(w, pc):
    x, p = w[-1], w[-2] & 0xFFF
    n = len(w) - 1
    alto, ba = 0, 12 * (n - 1)
    for q in w[:-2]:
        alto = alto << 12 | q & 0xFFF
    A, C, k4, topo = p >> 4 & 15, p & 15, p >> 8, x >> 12
    if topo == 14 and not x & 1 and x >> 5 & 7 == 1 and n == 1:  # par: destino em modo 32 bits
        return Ins('', (2, 3, 4), (), 'chamada', pc + (sx(p, 12) << 9) + ((x >> 8 & 15) << 4 | x >> 1 & 15) * 2)
    if topo == 14 and x >> 4 & 15 in (4, 6) and n == 1 and not x >> 8 & 15:  # lista de registradores
        regs = [k for k in range(16) if (p << 4 | x & 15) >> k & 1]
        return Ins(('empilha ' if x >> 4 & 15 == 4 else 'desempilha ') + ', '.join(R[k] for k in regs),
                   () if x >> 4 & 15 == 4 else tuple(regs), tuple(regs) if x >> 4 & 15 == 4 else ())
    if topo == 14 and x & 1 and x >> 5 & 7:
        baixo, g = (x >> 8 & 15) << 4 | x >> 1 & 15, x >> 5 & 7
        if g == 1 and n == 1:
            return Ins('', (2, 3), (), 'chamada', pc + (sx(p, 12) << 9) + baixo * 2)
        if g == 1 and n == 2 and x >> 12 == 14 and w[0] & 15 < 15:  # chamada com condicao
            i = Ins('', (2, 3), (), 'chamada', pc + (sx(alto >> 4, 8) << 21) + (p << 9) + baixo * 2)
            i.extra = {'cond': alto & 15}
            return i
        if g >= 4 and n == 1:
            return _salto(pc + ((sx(p >> 4, 8) << 10) + ((x >> 8 & 15) << 6) + (x >> 1 & 0x3F)) * 2, COND[C])
    if topo == 14 and x >> 4 & 15 == 5 and n == 2 and w[0] == 0xF780:
        v = FLASH + (p << 8 | (x >> 8 & 15) << 4 | x & 15)
        return Ins(f'empilha {num(v)}', ptr=v)
    if topo == 14 and x >> 4 & 15 == 4 and n == 1 and x >> 8 & 15 == 12:
        return Ins('', (), (12,), 'laco', pc + (p << 3) + (x & 14))
    if topo == 14 and x >> 4 & 15 in (4, 6) and n == 1:  # lista com registradores especiais, em pares entrada/saida
        return Ins('salva registradores', tipo='prologo') if x >> 4 & 15 == 4 else Ins('restaura registradores', tipo='epilogo')
    if topo == 14 and x >> 4 & 15 in (4, 6):
        return None
    if topo == 14 and x >> 5 & 7 == 2:
        v = (alto << 12 | p) << 8 | (x >> 8 & 15) << 4 | x & 15
        return Ins(f'empilha {num(v)}', certo=x >> 4 & 15 == 5)
    if x >> 14 == 1:
        v = sx(alto << 20 | (p >> 4) << 13 | (x >> 11 & 7) << 10 | x & 0x3FF, 21 + ba)
        v &= 0xFFFFFFFF if v > 0 or n > 1 else -1
        ptr = v if v >> 24 == 0x78 else None
        if x & 0x400:
            return _bin(C, C, '+', v, True)
        return Ins(f'{R[C]} = {num(v)}', (C,), (), ptr=ptr)
    if x >> 13 == 1:
        v = sx(alto << 14 | (k4 & 3) << 12 | (x >> 11 & 3) << 10 | x & 0x3FF, 14 + ba)
        return _bin(C, A, '-' if x & 0x400 else '+', v, True)
    if x >> 14 == 2:
        op = x >> 9 & 7
        return _mem(op, A, sx(alto << 13 | (k4 & 3) << 11 | (x >> 12 & 3) << 9 | x & 0x1FF, 13 + ba) * TAM[op], C)
    if x >> 13 == 0:
        return _bin(C, A, '&', sx(alto << 17 | k4 << 13 | x & 0x1FFF, 17 + ba), True)
    if topo == 14 and not x & 0x1F0:
        op = x >> 9 & 7
        return _mem(op, A, 0, C, k4) if n == 1 else None
    # familia com destino no ultimo digito e origem no primeiro digito do prefixo
    A, B, cc, D, op, i8 = p >> 8, p >> 4 & 15, p & 15, x & 15, x >> 4, p & 0xFF
    if topo not in (12, 13):
        return None
    if op == 0xCF3 and n == 1 and A == 0 and i8 == 0:
        return Ins('empilha 0')
    if op == 0xCF0 and p == 0x30F:
        return Ins(f'{R[D]} = SP', (D,))
    if op == 0xCF0 and p == 0x31F:
        return Ins('SP += rMAC', (), (1,))
    if op == 0xC04 and n == 1 and cc == 15:
        return _bin(D, A, '+c', B)
    if op == 0xDD9 and n == 1 and p == 0:
        return Ins(f'{R[D]} = Div', (D,))
    if op == 0xCE0 and n == 1 and D == 0 and B == 0:
        i = Ins(f'chama *{R[A]}', (2, 3), (A,), 'chama_reg')
        if cc != 15:
            i.extra = {'cond': cc}
        return i
    if op == 0xCD9 and i8 == 0:
        return Ins(f'Div = {R[D]} / {R[A]}', (), (A, D))
    # x[11:7] escolhe a conta; o resto escolhe de onde vem o segundo valor
    if n == 1 and op in (0xC18, 0xC38) and cc == 15:
        return Ins(f"u32[{R[D]}] = {R[A]} {'+' if op == 0xC18 else '-'} {R[B]}", (), (A, B, D))
    if n == 1 and op in (0xC84, 0xC88, 0xC8C, 0xC90, 0xC98) and cc == 15:
        return _bin(D, A, {0xC84: '|', 0xC88: '^', 0xC8C: '<<', 0xC90: '<<s', 0xC98: '*'}[op], B)
    if n == 1 and 0xCA0 <= op <= 0xCCC and op & 3 == 0 and op & 0xF0 != 0xB0:
        return Ins(f"rMAC {'+=' if op < 0xCC0 else '='} {R[A]} * {R[B]} ({('UU', 'US', 'SU', 'SS')[op >> 2 & 3]})", (1,),
                   (A, B, 1) if op < 0xCC0 else (A, B))
    if n == 1 and topo == 12 and op & 0xF in (0, 8):  # tres registradores, com condicao
        conta = {0xC0: '+', 0xC2: '-', 0xC3: '-', 0xC8: '&', 0xC4: None}.get(op >> 4)
        if conta:
            mb, ma = op & 0xF == 8, op >> 4 == 0xC3
            a = f'u32[{R[A]}]' if ma else R[A]
            b = f'u32[{R[B]}]' if mb else R[B]
            if D == 0:
                i = Ins(f'compara {a}, {b}' if conta == '-' else f'testa {a} {conta} {b}', (), (A, B), 'cmp',
                        extra={'cmp': (a, b) if conta == '-' else (f'({a} {conta} {b})', '0')})
            elif mb or ma:
                i = Ins(f'{R[D]} = {a} {conta} {b}', (D,), (A, B))
            else:
                i = _bin(D, A, conta, B)
            if cc != 15:
                i.txt, i.extra = f'se ({COND[cc]}) {i.txt}', {**i.extra, 'cond': cc}
            return i
    if op == 0xCE4 and n == 1:  # soma pequena com condicao: contagem e booleano
        i = _bin(D, A, '+', sx(B, 4) >> 1, True)
        if cc != 15:
            i.txt, i.extra = f'se ({COND[cc]}) {i.txt}', {'cond': cc}
        return i
    if i8 == 0 and n == 1 and op in (0xC03, 0xC07, 0xC23, 0xC83, 0xC87, 0xC8B, 0xC9B) and D:  # acumulador: D = D conta A
        return _bin(D, D, {0xC03: '+', 0xC07: '+c', 0xC23: '-', 0xC83: '&', 0xC87: '|', 0xC8B: '^', 0xC9B: '*'}[op], A)
    # constante: 2*i + bit 12 com um prefixo; valor direto com dois
    v = sx(i8, 8) * 2 + (topo == 13) if n == 1 else sx(alto << 8 | i8, 8 + ba)
    f = op & 0xEFF
    if f == 0xCF1:  # operacoes de pilha
        if A == 3 and D == 0:
            return Ins(f"SP {'-' if v < 0 else '+'}= {abs(v)}")
        if A == 15:
            return Ins(f'empilha {R[D]} + {num(v)}', (), (D,))
        if A in (10, 14) and n == 1:
            m = f"u32[{'SP' if v < 0 else 'FP'} {'-' if v < 0 else '+'} {num(abs(v))}]"
            return Ins(f'{R[D]} = {m}', (D,)) if A == 10 else Ins(f'{m} = {R[D]}', (), (D,))
    if op == 0xCF3 and p == 0x400:
        return Ins(f'desempilha {R[D]}', (D,))
    if f in (0xCE9, 0xCED) and n == 1:
        return Ins(f"{R[D]} = {num(v)} {'<<' if f == 0xCE9 else '<<s'} {R[A]}", (D,), (A,))
    if f in (0xC09, 0xC29) and n == 2:
        m, s = f'u32[{num(v)}]', '+' if f == 0xC09 else '-'
        if D == 0:
            return Ins(f'compara {R[A]}, {m}' if s == '-' else f'testa {R[A]} + {m}', (), (A,), 'cmp',
                       extra={'cmp': (R[A], m) if s == '-' else (f'({R[A]} + {m})', '0')})
        return Ins(f'{R[D]} = {R[A]} {s} {m}', (D,), (A,))
    if f == 0xC11:
        return Ins(f'{R[D]} = u32[{R[A]}] + {num(v)}' if v >= 0 else f'{R[D]} = u32[{R[A]}] - {num(-v)}', (D,), (A,))
    if f == 0xC65:
        return Ins(f'{R[D]} = ~{R[A]}' if v == -1 else f'{R[D]} = {num(v)} - {R[A]}', (D,), (A,))
    if f in (0xC05, 0xC85, 0xC99, 0xC89, 0xC81):
        i = _bin(D, A, {0xC05: '+c', 0xC85: '|', 0xC99: '*', 0xC89: '^', 0xC81: '&'}[f], v, True)
        return i
    if f in (0xC8D, 0xC91):
        v = sx((i8 << 1 | topo & 1) & 0xFF, 8)
        if v == 0 or D > 13:  # monta ou le partes do acumulador de 72 bits; quais partes, nao se sabe
            return Ins(f'{R[D]} = op_{op:03x}({R[A]}, {p:#x})', (D,), (A, D), certo=False)
        return _bin(D, A, ('<<' if v > 0 else '>>') + ('s' if f == 0xC91 and v < 0 else ''), abs(v), True)
    return Ins(f'{R[D]} = op_{op:03x}({R[A]}, {num(v)})', (D,), (A,), certo=False)


def decodificar(w, pc):
    i = _curta(w[0], pc) if len(w) == 1 else _longa(w, pc)
    if i is None:
        i = Ins('op(' + ' '.join('%04x' % q for q in w) + ')', certo=False)
    return i


def muda_flags(i):
    """Contas, leituras e copias atualizam as condicoes de salto; constantes e enderecos locais nao."""
    if i.tipo == 'cmp':
        return 'cond' not in i.extra
    d = i.txt.split(' = ', 1)[-1]
    return i.tipo == 'op' and ' = ' in i.txt and bool(i.dst and i.dst[0]) and not d.startswith('&FP') \
        and not d.lstrip('-')[0].isdigit() and 'cond' not in i.extra
