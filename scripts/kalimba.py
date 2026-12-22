"""Decodificador das instrucoes Kalimba (modo de 16 bits com prefixos) deduzido do firmware do V6 PRO+
e conferido com o desmontador da Qualcomm (11_comparar_oficial.py).

decodificar(palavras, pc) -> Ins. Enderecos sao em bytes, relativos ao inicio da particao 9.
Instrucoes ainda sem significado confirmado viram op_XXX(...) com certo=False.
"""
import re
from dataclasses import dataclass, field, replace

R = ['0', 'rMAC', 'r0', 'r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7', 'r8', 'r9', 'r10', 'rLink', 'FP', 'r15',
     'MAC', 'MACB', 'carry', 'carry2']  # 16 em diante: acumuladores de 72 bits e transporte (ver expandir)
TIPO = ['s8', 'u8', 's16', 'u16', 'u32', 'u8', 'u16', 'u32']  # 0-4 leitura, 5-7 escrita
TAM = [1, 1, 2, 2, 4, 1, 2, 4]
FLASH = 0x78000000
# condicoes do salto longo (4 bits) e do curto (3 bits)
COND = ['==', '!=', '>=u', '<u', 'neg', 'pos', 'v', 'nv', '>u', '<=u', '>=', '<', '>', '<=', '?', 'sempre']
CURTA = ['==', '!=', '<u', '>=', '<', '>', '<=', 'sempre']
# registradores de indice e de tamanho, usados so na partida do chip e nas interrupcoes
BANCO2 = ['I0', 'I1', 'I2', 'I3', 'I4', 'I5', 'I6', 'I7', 'M0', 'M1', 'M2', 'M3', 'L0', 'L1', 'L4', 'L5']
# 16 valores de deslocamento curto
DESLOC = [1, 2, 3, 4, 5, 6, 7, 8, 12, 14, 16, 20, 22, 24, 31, 32]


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
        if o == 5 and x >> 6 & 7 == 0 and c == 0 and a:
            return Ins(f'I0 = {R[a]}', (), (a,))
        if o == 5:
            return Ins(f'{BANCO2[x >> 5 & 8 | c]} = {R[a]}', (), (a,), certo=False)
        if o in (1, 3):
            return _bin(c, a, '+c' if o == 1 else '-c', b)
        return None
    if topo == 1:
        if a and 0x1C00 < x < 0x1C40:
            regs = tuple(range(a, a + c)) if c else (a + 6,)
            return Ins('empilha ' + ', '.join(R[k] for k in regs), (), regs)
        if a and x >= 0x1C00:
            alto4 = 2 if x & 0x80 else 1  # FP e rLink, ou so FP
            return Ins('salva registradores', (), (), 'prologo', extra={'pilha': 4 * (alto4 + c) + 16 * (x >> 8 & 3)})
        if a == 0:  # endereco de variavel local
            return Ins(f'{R[c]} = &FP[{num((x >> 6 & 0x3F) * 4)}]', (c,), (14,))
        return _bin(c, a, ['&', '|', '^', '<<', '<<s', '*'][x >> 9 & 7], b)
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
        if 0x4800 < x < 0x4840 and a and c:
            regs = tuple(range(a, a + c))
            return Ins('desempilha ' + ', '.join(R[k] for k in regs), regs)
        if 0x4800 <= x < 0x4C00:
            return Ins('restaura registradores', (), (), 'epilogo')
        return None
    if topo == 5:
        if a == 0 and x & 0xC00 != 0xC00:
            return Ins(f'{R[c]} = &FP[{num((64 + (x >> 6 & 63)) * 4)}]', (c,), ())
        op = '>>s' if x & 0x800 else '<<' if x & 0x400 else '>>'
        if x & 0xC00 == 0xC00:
            return None
        return _bin(c, a, op, DESLOC[k4], True)
    if topo == 6:
        return _salto(pc + sx(x & 0x1FF, 9) * 2, CURTA[x >> 9 & 7])
    if topo == 7:
        k, g = x >> 3 & 31, x >> 8 & 15
        if g == 1:
            return Ins(f'{R[c + 8]} = {num(k)}', (c + 8,), ())
        if g in (3, 11):
            return Ins(f'{BANCO2[c + 8]} = {k - 32 if g == 11 else k}', certo=False)
        if g == 5:
            return _bin(c + 8, c + 8, '+', k, True)
        if g in (12, 13):
            c += 8 * (g & 1)
            return _bin(c, c, '-', 32 - k, True)
        return None
    if topo == 12:
        k = k4 | (x >> 10 & 1) << 4
        v = {24: 0x7FFF, 25: 0x8000, 26: 0xFFFF, 27: 0x10000, 28: 0xFFFFF, 29: 0x7FF00000, 30: 0x7FFFFFFF, 31: 0x80000000}.get(k)
        return _bin(c, a, '|' if x >> 11 & 1 else '&', v or mascara(k), True)
    if topo == 13:
        op = x >> 9 & 7
        k = x >> 3 & 0x3F  # 0-55 = variavel local; 56-63 = -8 a -1, argumentos recebidos pela pilha
        return _mem(op, 14, (k - 64 if k > 55 else k) * TAM[op], c)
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
        if 0 in regs:  # bit 0 = FP: e a entrada ou a saida de uma funcao
            return Ins('salva registradores', tipo='prologo', extra={'pilha': 4 * len(regs)}) if x >> 4 & 15 == 4 \
                else Ins('restaura registradores', tipo='epilogo')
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
        if g >= 4 and n < 3:
            return _salto(pc + ((sx(alto << 8 | p >> 4, 8 + ba) << 10) + ((x >> 8 & 15) << 6) + (x >> 1 & 0x3F)) * 2, COND[C])
    if topo == 14 and x >> 4 & 15 == 5 and n == 2 and w[0] == 0xF780:
        v = FLASH + (p << 8 | (x >> 8 & 15) << 4 | x & 15)
        return Ins(f'empilha {num(v)}', ptr=v)
    if topo == 14 and x >> 4 & 15 == 4 and n == 1 and x >> 8 & 15 == 12:
        return Ins('', (), (12,), 'laco', pc + (p << 3) + (x & 14))
    if topo == 14 and x >> 4 & 15 in (4, 6) and n == 1:  # lista com registradores especiais, em pares entrada/saida
        n4 = 4 * bin(p << 4 | x & 15).count('1') + 16 * (x >> 8 & 3)
        return Ins('salva registradores', tipo='prologo', extra={'pilha': n4}) if x >> 4 & 15 == 4 else Ins('restaura registradores', tipo='epilogo')
    if topo == 14 and x >> 4 & 15 in (4, 6):
        return None
    if topo == 14 and x >> 5 & 7 == 2:
        v = sx((alto << 12 | p) << 8 | (x >> 8 & 15) << 4 | x & 15, 20 + ba)
        return Ins(f'empilha {num(v)}', certo=x >> 4 & 15 == 5)
    if x >> 14 == 1:
        v = sx(alto << 20 | (p >> 4 & 0x7F) << 13 | (x >> 11 & 7) << 10 | x & 0x3FF, 20 + ba)
        v &= 0xFFFFFFFF if v > 0 or n > 1 else -1
        ptr = v if v >> 24 == 0x78 else None
        if x & 0x400:
            return _bin(C, C, '+', v, True)
        if p >> 11:
            return Ins(f'{BANCO2[C]} = {num(v)}', certo=False, ptr=ptr)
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
        return _mem(op, A, 0, C, x & 15) if n == 1 and not k4 else None  # x & 15 = registrador de indice
    # familia com destino no ultimo digito e origem no primeiro digito do prefixo
    A, B, cc, D, op, i8 = p >> 8, p >> 4 & 15, p & 15, x & 15, x >> 4, p & 0xFF
    if topo not in (12, 13):
        return None
    if op == 0xCF3 and n == 1 and A == 0 and i8 == 0:
        return Ins(f'empilha {R[D]}', (), (D,))
    if op == 0xCF3 and p == 0x600 and D == 15:
        return Ins('SP = desempilha')
    if op in (0xCD1, 0xDD1, 0xCD5, 0xDD5) and n == 1:  # 32 bits com deslocamento nao multiplo de 4
        return _mem(4 if op & 4 == 0 else 7, A, sx(i8, 8) * 2 + (topo == 13), D)
    if op == 0xCF5 and n == 2 and alto >> 4 in (4, 6, 12):  # 16 bits em endereco impar
        return _mem({4: 2, 6: 3, 12: 6}[alto >> 4], A, sx((alto & 7) << 8 | i8, 11), D)
    if op == 0xC02 and p == 0x010 and D == 0:
        return Ins('rMAC = u32[I0]', (1,))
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
    if op == 0xCDC and n == 1 and D == 0 and i8 < 16 and A == 13:
        return Ins('retorna', tipo='retorno') if cc == 15 else Ins('', (), (), 'retorno_se', None, COND[cc])
    if op == 0xCDC and p == 0xE0F and D == 0:
        return Ins('fim da interrupcao', tipo='retorno', certo=False)
    if op == 0xCD8 and n == 1 and B == 0 and cc == 15:
        return Ins(f'{R[D]} = SIGNDET {R[A]}', (D,), (A,), certo=False)
    if op == 0xC8D and n == 2 and D == 0:
        return Ins(f'kalcode({x & 0xFFF:#x}, {p:#x})', certo=False)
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
    if op == 0xCE4 and n == 1 and B in (2, 3, 10, 14, 15):  # soma pequena com condicao, ou extensao de sinal
        if B > 13:
            i = Ins(f'{R[D]} = (s{8 * (B - 13)}){R[A]}', (D,), (A,))
        else:
            i = _bin(D, A, '+', {2: 1, 3: -1, 10: 2}[B], True)
        if cc != 15:
            i.txt, i.extra = f'se ({COND[cc]}) {i.txt}', {'cond': cc}
        return i
    if i8 == 0 and n == 1 and op in (0xC03, 0xC07, 0xC23, 0xC83, 0xC87, 0xC8B, 0xC9B) and D:  # acumulador: D = D conta A
        return _bin(D, D, {0xC03: '+', 0xC07: '+c', 0xC23: '-', 0xC83: '&', 0xC87: '|', 0xC8B: '^', 0xC9B: '*'}[op], A)
    # constante: 2*i + bit 12 com um prefixo; valor direto com dois
    v = sx(i8, 8) * 2 + (topo == 13) if n == 1 else sx(alto << 8 | i8, 8 + ba)
    f = op & 0xEFF
    if f == 0xCF1:  # operacoes de pilha
        if n == 2:
            v = sx(v & 0xFFFF, 16)
        if A == 3 and D == 0:
            return Ins(f"SP {'-' if v < 0 else '+'}= {abs(v)}")
        if A == 15:
            return Ins(f'empilha {R[D]} + {num(v)}', (), (D,))
        if A in (10, 14) and n == 1:
            # registradores do banco 3: 0-2 = partes alta, media e baixa de rMAC; 7-9 = as de rMACB
            m = f"u32[{'SP' if v < 0 else 'FP'} {'-' if v < 0 else '+'} {num(abs(v))}]"
            if v < 0 or D % 7 > 2:
                return Ins(f'banco3[{D}] = {m}' if A == 10 else f'{m} = banco3[{D}]', certo=False)
            return Ins(m, extra={'acc': ('le' if A == 10 else 'grava', D // 7, D % 7, m)})
    if op == 0xCF3 and p == 0x400:
        return Ins(f'desempilha {R[D]}', (D,))
    if f in (0xCE9, 0xCED) and n == 1:
        return Ins(f"{R[D]} = {num(v)} {'<<' if f == 0xCE9 else '<<s'} {R[A]}", (D,), (A,))
    if f in (0xC09, 0xC29) and n == 2:
        if topo == 12:  # 13 = endereco positivo; 12 = com sinal, para os registradores do chip, no fim do espaco
            v = sx(v & 0xFFFF, 16)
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
        if n == 2 and alto in (4, 5, 6) and D > 13 and i8 == 0:  # poe uma parte do acumulador
            return Ins(f'{R[D]} parte', extra={'acc': ('poe', D - 14, (1, 2, 0)[alto - 4], A)})
        if n == 2 and alto == 1 and D == 14 and i8 == 0:  # acumulador inteiro = registrador na parte baixa
            return Ins(f'rMAC baixa = {R[A]}', extra={'acc': ('inteiro', 0, 2, A)})
        if v == 0 or D > 13 or D == 1 and A == 15:
            return Ins(f'{R[D]} = {R[A]} desloca', extra={'acc': ('desloca', D, A, v, f == 0xC91)})
        return _bin(D, A, ('<<' if v > 0 else '>>') + ('s' if f == 0xC91 and v < 0 else ''), abs(v), True)
    return Ins(f'{R[D]} = op_{op:03x}({R[A]}, {num(v)})', (D,), (A,), certo=False)


def decodificar(w, pc):
    i = _curta(w[0], pc) if len(w) == 1 else _longa(w, pc)
    if i is None:
        i = Ins('op(' + ' '.join('%04x' % q for q in w) + ')', certo=False)
    if re.match(r'FP = .*[^)]$', i.txt):  # em contas, o registrador 14 e o de estado; FP so existe como base de memoria
        i.txt, i.dst, i.src = i.txt.replace('FP', 'rFlags'), (), tuple(r for r in i.src if r != 14)
    return i


def muda_flags(i):
    """Contas, leituras, escritas e copias atualizam as condicoes de salto; constantes e enderecos locais nao."""
    if i.tipo == 'cmp':
        return 'cond' not in i.extra
    d = i.txt.split(' = ', 1)[-1]
    if i.extra.get('mudo'):
        return False
    if re.match(r'u\d+\[', i.txt):
        return True
    return i.tipo == 'op' and ' = ' in i.txt and bool(i.dst and i.dst[0]) and not d.startswith('&FP') \
        and not d.lstrip('-')[0].isdigit() and 'cond' not in i.extra


def muda_carry(i):
    """Somas, subtracoes e comparacoes deixam o transporte; o resto nao mexe nele."""
    d = i.txt.split(' = ', 1)[-1]
    return i.tipo == 'cmp' and 'cond' not in i.extra or i.tipo == 'op' and not i.txt.startswith(('u', 'SP')) and bool(
        re.match(r'(\w+ [+-]c? \w+|-r\w+|\w+ << 1)$', d)) and 'cond' not in i.extra


NOME_ACC = ('MAC', 'MACB')
PARTE = ('alta', 'meio', 'baixa')


def expandir(ins):
    """Torna explicito o que a instrucao faz por baixo: transporte (carry) e acumulador de 72 bits."""
    ins = list(ins)
    for n, (pc, w, i) in enumerate(ins):
        if i.tipo == 'retorno_se':  # retorno com condicao = salto para o proximo retorno da funcao
            fim = next(q for q, _, j in ins[n:] if j.tipo == 'retorno')
            ins[n] = pc, w, _salto(fim, i.cond)
    acc = any('acc' in i.extra or re.search(r'\((UU|US|SU|SS)\)$', i.txt) for _, _, i in ins)
    out, ligados = [], set()
    for n, (pc, w, i) in enumerate(ins):
        def poe(txt, mudo=True):
            e, d = txt.split(' = ', 1)
            nomes = re.findall(r'\b(?:rMAC|MACB|MAC|carry2|carry|rLink|FP|r\d+)\b', d if '[' not in e else txt)
            out.append((pc, w, Ins(txt, (R.index(e),) if e in R else (), tuple(R.index(x) for x in nomes),
                                   extra={'mudo': True} if mudo else {})))
        # transporte usado por uma instrucao seguinte?
        quer = None
        if muda_carry(i):
            for _, _, j in ins[n + 1:]:
                m = re.search(r' ([+-])c ', j.txt)
                if m:
                    quer = m.group(1)
                    break
                if j.tipo not in ('op', 'cmp') and not (j.tipo == 'salto' and j.cond != 'sempre') or muda_carry(j):
                    break
        d = i.txt.split(' = ', 1)[-1]
        com = re.match(r'(?:testa )?(\w+) ([+-])c (\w+)$', d)
        if quer:
            m = re.match(r'(?:testa )?(\w+) ([+-])c? (\w+)$', d) or re.match(r'compara (\w+)(,) (\w+)$', d) or re.match(r'()(-)(\w+)$', d)
            dobro = re.match(r'(\w+) << 1$', d)
            a, o, b = (dobro.group(1), '+', dobro.group(1)) if dobro else m.groups()
            o = '-' if o == ',' else o
            ligados.add(id(j))
            f = 'vai_um' if o == '+' else 'empresta' if quer == '-' else '1 - empresta'
            poe(f"{'carry2' if com else 'carry'} = {f}({a or 0}, {b}, {'carry' if com else 0})")
        if com:
            assert id(i) in ligados, (hex(pc), i.txt)
            a, o, b = com.groups()
            if i.tipo == 'cmp':
                k = next((q for q in range(n + 1, min(n + 3, len(ins))) if ins[q][2].tipo == 'salto'), None)
                if not quer and k and ins[k][2].cond in ('<u', '>=u'):
                    v = f'empresta({a}, {b}, carry)'
                    out.append((pc, w, Ins(f'testa {v}', (), i.src + (18,), 'cmp', extra={'cmp': (v, '0')})))
                    a2, b2, j = ins[k]
                    ins[k] = a2, b2, replace(j, cond='!=' if j.cond == '<u' else '==')
            else:
                poe(f'{R[i.dst[0]]} = ({a} {o} {b}) {o} carry', False)
            if quer:
                poe('carry = carry2')
            continue
        if not acc:
            out.append((pc, w, i))
            continue
        x = i.extra.get('acc')
        mul = re.match(r'rMAC (\+?=) (\w+) \* (\w+) \((\w\w)\)$', i.txt)
        des = re.match(r'(\w+) = (rMAC|r15) (<<s?|>>s?) (0x\w+|\d+)$', i.txt)
        if x and x[0] == 'le':
            poe(f'{NOME_ACC[x[1]]} = acc_{PARTE[x[2]]}({NOME_ACC[x[1]]}, {x[3]})')
        elif x and x[0] == 'grava':
            poe(f'{x[3]} = parte_{PARTE[x[2]]}({NOME_ACC[x[1]]})')
            continue
        elif x and x[0] == 'inteiro':
            poe(f'MAC = acc_baixa(0, {R[x[3]]})')
        elif i.txt.startswith('Div = rMAC / '):  # dividendo de 64 bits
            r = i.txt[13:]
            out.append((pc, w, Ins(f'Div = MAC / {r}', i.dst, (16, R.index(r)))))
            continue
        elif x and x[0] == 'poe':
            poe(f'{NOME_ACC[x[1]]} = acc_{PARTE[x[2]]}({NOME_ACC[x[1]]}, {R[x[3]]})')
        elif mul:
            v = f'acc_mul_{mul.group(4).lower()}({mul.group(2)}, {mul.group(3)})'
            poe(f'MAC = acc_soma(MAC, {v})' if mul.group(1) == '+=' else f'MAC = {v}', False)
        elif x and x[0] == 'desloca' or des:
            if x:
                _, D, A, v, arit = x
                D = 1 if D == 14 else D
            else:
                D, A = R.index(des.group(1)), R.index(des.group(2))
                v, arit = int(des.group(4), 0) * (1 if '<' in des.group(3) else -1), des.group(3).endswith('s')
            org = {1: 'MAC', 15: 'MACB'}.get(A) or f'acc_de({R[A]})'
            v = org if v == 0 else f"acc_{'esq' if v > 0 else 'dirs' if arit else 'dir'}({org}, {abs(v)})"
            if D not in (1, 15):
                poe(f'{R[D]} = parte_meio({v})', False)
                continue
            poe(f"{NOME_ACC[D == 15]} = {v}", False)
        else:
            out.append((pc, w, i))
            for r in (1, 15):
                if r in i.dst:
                    poe(f'{NOME_ACC[r == 15]} = acc_de({R[r]})')
            continue
        # a visao de 32 bits acompanha o acumulador
        k = out[-1][2].dst[0]
        poe(f"{'rMAC' if k == 16 else 'r15'} = parte_meio({R[k]})")
    # acesso indireto por I0 logo depois de I0 = registrador
    for n, (pc, w, i) in enumerate(out):
        if i.txt == 'rMAC = u32[I0]':
            k = next(q for q in range(n - 1, -1, -1) if out[q][2].txt.startswith('I0 = '))
            r = out[k][2].txt[5:]
            assert not any(R.index(r) in q[2].dst for q in out[k + 1:n])
            out[n] = (pc, w, Ins(f'rMAC = u32[{r}]', (1,), (R.index(r),)))
            out[k] = (out[k][0], out[k][1], Ins('nada'))
    return out
