"""Prova com resultado conhecido: roda no PC rotinas do firmware compilado e compara com o Python.
SHA-256, sprintf, contas de double, divisoes de 64 bits e a multiplicacao modular de 2048 bits do RSA.
Uso: 8_provar.py particoes build [versao]"""
import collections, ctypes, hashlib, operator, os, random, re, signal, struct, sys
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from kalimba import FLASH
from programa import Programa

M = 0xFFFFFFFF
# enderecos na 1.7.0; na outra versao, a funcao com as mesmas instrucoes
ROTINAS = {'sprintf': 0x7BBFE, 'dsoma': 0x7D130, 'dsub': 0x7DC08, 'dmul': 0x7D84A, 'int_double': 0x7DBAC, 'uint_double': 0x7DC86,
           'dneg': 0x7DB82, 'div6432': 0x394, 'divs64': 0x7DD18, 'divu': 0x7DE04, 'modu': 0x7DE22, 'modmul': 0x6E500,
           'fixo': 0x7C472, 'move': 0x76C82, 'zera': 0x7DD0C}


class Compilado:
    """O C gerado, compilado pelo gcc."""

    def __init__(self, p, so, flash):
        self.L = ctypes.CDLL(so)
        assert self.L.inicia(flash.encode()) == 0
        self.L.procura.restype = ctypes.c_void_p
        self.base = ctypes.c_void_p.in_dll(self.L, 'M').value
        self.sp, self.r1 = (ctypes.c_uint32.in_dll(self.L, n) for n in ('SP', 'ret_r1'))
        self.tipo = ctypes.CFUNCTYPE(ctypes.c_uint32, *[ctypes.c_uint32] * 4)

    def chama(self, pc, *a, pilha=()):
        for k, v in enumerate(reversed(pilha)):
            self.grava(0x18000 + 4 * k, struct.pack('<I', v & M))
        self.sp.value = 0x18000 + 4 * len(pilha)
        r = self.tipo(self.L.procura(pc | 1))(*[x & M for x in a], *[0] * (4 - len(a)))
        return r, self.r1.value

    def grava(self, e, b):
        ctypes.memmove(self.base + e, b, len(b))

    def le(self, e, n):
        return ctypes.string_at(self.base + e, n)


def forma(f):
    return tuple(re.sub(r'0x\w+|\d{3,}', 'N', i.txt) or i.tipo for _, _, i in f.ins)


def localiza(p, ref):
    if p.versao == ref.versao:
        return dict(ROTINAS)
    por = collections.defaultdict(list)
    for f in p.funcoes.values():
        por[forma(f)].append(f.inicio)
    r = {}
    for nome, a in ROTINAS.items():
        x = por[forma(ref.funcoes[a])]
        r[nome] = a if a in x else x[0]
    return r


def provas(m, p, onde):
    """Gera (grupo, descricao, obtido, esperado)."""
    g = random.Random(4)
    D = lambda x: struct.unpack('<2I', struct.pack('<d', x))
    F = lambda r: struct.unpack('<d', struct.pack('<2I', *r))[0]
    s32 = lambda x: x - (x >> 31 << 32)

    h0 = p.dados.find(struct.pack('<4I', 0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A))
    sha = next(f for f in p.funcoes.values() if any(i.ptr == FLASH + h0 for _, _, i in f.ins))
    for msg in (b'', b'abc', bytes(range(55)), b'x' * 56, b'EJEAS V6 PRO+ ' * 20):
        m.grava(0x1000, msg + b'\0')
        m.chama(sha.inicio, 0x1000, len(msg), 0x2000)
        yield 'SHA-256', msg[:12], m.le(0x2000, 32).hex(), hashlib.sha256(msg).hexdigest()

    def spf(fmt, *args):
        w, q = [], 0x4000
        m.grava(0x3000, fmt.encode() + b'\0')
        for a in args:
            if isinstance(a, str):
                m.grava(q, a.encode() + b'\0')
                w.append(q)
                q += len(a) + 8
            else:
                w += D(a)[::-1] if isinstance(a, float) else [a]
        m.chama(onde['sprintf'], 0x2000, pilha=[0x3000] + w)
        return m.le(0x2000, 512).split(b'\0')[0].decode('latin1')
    inteiros = [0, 1, -1, 42, -999, 2147483647, -2147483648]
    T = [(f, (g.choice(inteiros + [g.randrange(-10**6, 10**6)]),)) for _ in range(6)
         for f in ('%d', '%5d', '%-6d|', '%05d', '%+d', '% d', '%i', '%.4d', '%8.3d')]
    T += [(f, (g.choice([1, 255, g.getrandbits(31)]),)) for _ in range(6)
          for f in ('%x', '%X', '%08x', '%#x', '%u', '%lx', '%08lX', '%-8x|', '%o')]
    T += [(f, (s,)) for s in ('', 'abc', 'EJEAS V6') for f in ('%s', '%10s', '%-10s|', '%.3s')]
    T += [('a%d b%x c%s %% %c', (5, 255, 'oi', 66))]
    T += [(f, (x,)) for x in (0.0, 1.0, -1.5, 3.14159265, 123456.789, 1e-5, -2.5e10, 0.1, 99.99)
          for f in ('%f', '%.2f', '%10.3f', '%e', '%.3e', '%g', '%E', '%G', '%.0f', '%+.1f')]
    for f, a in T:
        yield 'sprintf', (f, a), spf(f, *a), f.replace('l', '') % a

    reais = [(g.uniform(-1e3, 1e3) * 10.0**g.randrange(-9, 9), g.uniform(-1e3, 1e3) * 10.0**g.randrange(-9, 9)) for _ in range(300)]
    for nome, o in (('dsoma', operator.add), ('dsub', operator.sub), ('dmul', operator.mul)):
        for x, y in reais:
            yield 'double', (nome, x, y), F(m.chama(onde[nome], *D(x), *D(y))), o(x, y)
    for x, _ in reais[:50]:
        yield 'double', ('dneg', x), F(m.chama(onde['dneg'], *D(x))), -x
    for n in inteiros + [g.getrandbits(32) for _ in range(50)]:
        yield 'double', ('int_double', n), F(m.chama(onde['int_double'], n)), float(s32(n & M))
        yield 'double', ('uint_double', n), F(m.chama(onde['uint_double'], n)), float(n & M)

    for _ in range(300):
        n, q = g.getrandbits(g.randrange(1, 65)), g.getrandbits(g.randrange(1, 32)) or 1
        r = m.chama(onde['div6432'], n, n >> 32, q, 0x1000)
        yield 'divisao', (n, q), (r[1] << 32 | r[0], int.from_bytes(m.le(0x1000, 4), 'little')), divmod(n, q)
        a, b = g.getrandbits(g.randrange(1, 33)), g.getrandbits(g.randrange(1, 32)) or 1
        yield 'divisao', (a, b), (m.chama(onde['divu'], a, b)[0], m.chama(onde['modu'], a, b)[0]), divmod(a, b)
        n, q = n >> 1, g.getrandbits(g.randrange(1, 63)) or 1
        sn, sq = g.choice((1, -1)), g.choice((1, -1))
        r = m.chama(onde['divs64'], sn * n, sn * n >> 32, sq * q, sq * q >> 32)
        yield 'divisao', (sn * n, sq * q), r[1] << 32 | r[0], sn * sq * (n // q) & (1 << 64) - 1

    # multiplicacao de Montgomery: a = a * b / 2^2048 mod n, palavras de 16 bits da mais alta para a mais baixa
    P = lambda x: b''.join(struct.pack('<H', x >> 16 * k & 0xFFFF) for k in reversed(range(128)))
    for _ in range(4):
        n = g.getrandbits(2048) | 1 << 2047 | 1
        a, b = g.randrange(n), g.randrange(n)
        m.grava(0x1000, P(a)); m.grava(0x2000, P(b)); m.grava(0x3000, P(n) + struct.pack('<H', -pow(n, -1, 1 << 16) & 0xFFFF))
        m.chama(onde['modmul'], 0x1000, 0x2000, 0x3000)
        r = int(''.join('%04x' % x for x in struct.unpack('<128H', m.le(0x1000, 256))), 16)
        yield 'RSA 2048', hex(n)[:12], r % n, a * b * pow(1 << 2048, -1, n) % n

    for x in (0.5, 1.0, 3.5, -0.5, -3.75, 0.142222, 200.125):
        v = int(x * 2**63) & (1 << 72) - 1
        m.grava(0x1000, struct.pack('<3I', (v >> 64) - (v >> 71 << 8) & M, v >> 32 & M, v & M))
        m.chama(onde['fixo'], 0x2000, 0x1000, ord('k'), 0, pilha=[0, 6])
        yield 'ponto fixo de 72 bits', x, m.le(0x2000, 64).split(b'\0')[0].decode(), '%.6f' % x

    for n in (0, 1, 3, 4, 7, 16, 63):
        for o, d in ((0x1000, 0x2000), (0x1001, 0x2002), (0x1000, 0x1003), (0x1005, 0x1000)):
            m.grava(0x0FF0, bytes(k & 255 for k in range(0x1100)))
            esp = bytearray(m.le(d - 4, n + 8))
            esp[4:4 + n] = m.le(o, n)
            m.chama(onde['move'], d, o, n)
            yield 'memoria', ('move', o, d, n), m.le(d - 4, n + 8), bytes(esp)


if __name__ == '__main__':
    pasta, build = sys.argv[1:3]
    ref = Programa(pasta, '1.7.0')
    saida = 0
    for v in sys.argv[3:] or ('1.4.0', '1.7.0'):
        p = ref if v == '1.7.0' else Programa(pasta, v)
        m = Compilado(p, os.path.join(build, f'v6pro_plus_{v}.so'), os.path.join(pasta, f"p9_{v.replace('.', '')}.bin"))
        signal.alarm(60)
        ok, tot, ruim = collections.Counter(), collections.Counter(), []
        for grupo, oque, obtido, esperado in provas(m, p, localiza(p, ref)):
            tot[grupo] += 1
            ok[grupo] += obtido == esperado
            if obtido != esperado:
                ruim.append((grupo, oque, obtido, esperado))
        print(v, '; '.join(f'{x} {ok[x]}/{tot[x]}' for x in tot))
        for x in ruim[:8]:
            print('   ', *x)
        saida |= bool(ruim)
    sys.exit(saida)
