"""Compila o C gerado e roda cada funcao inteira ao lado das instrucoes originais, com entradas aleatorias.

As chamadas sao de mentira (registram os argumentos e devolvem valores sorteados), entao cada funcao e testada
isolada. Compara: sequencia de chamadas com argumentos e pilha, valor devolvido, altura da pilha e memoria.
Uso: 7_verificar.py particoes 1.7.0 [rodadas] [diferencas a mostrar]"""
import collections, ctypes, importlib.util, multiprocessing, os, random, re, struct, subprocess, sys, tempfile
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from kalimba import FLASH, R, muda_carry, muda_flags
from programa import Programa

M = 0xFFFFFFFF
M72 = (1 << 72) - 1
CFG = {'ram': 0x20000, 'sp': 0x18000, 'passos': 3000, 'rodadas': 24, 'topo': 8}
FICHA = re.compile(r'\s*(0x[0-9a-f]+|\d+|\(s8\)|\(s16\)|\(u8\)|\(u16\)|>>s|<<s|>>|<<|[+-]c\b|Div\.resto|\w+|.)')
CONDS = {'==': 'a == b', '!=': 'a != b', '<u': 'a < b', '>=u': 'a >= b', '>u': 'a > b', '<=u': 'a <= b', '<': 'S(a) < S(b)',
         '>=': 'S(a) >= S(b)', '>': 'S(a) > S(b)', '<=': 'S(a) <= S(b)', 'neg': 'S(a) < 0', 'pos': 'S(a) >= 0'}
CONDS = {k: eval(f'lambda a, b: {v}', {'S': lambda x: x - (x >> 31 << 32)}) for k, v in CONDS.items()}


class Demorou(Exception):
    pass


def S(x, n=32):
    x &= (1 << n) - 1
    return x - (x >> n - 1 << n)


def desl(a, d, arit):
    d = max(-32, min(32, S(d)))
    if arit:
        a = S(a)
    return (a << d if d >= 0 else a >> -d) & M


def mistura(x):
    x &= M
    x = (x ^ x >> 16) * 0x45D9F3B & M
    x = (x ^ x >> 16) * 0x45D9F3B & M
    return x ^ x >> 16


class Tradutor:
    """Expressao da instrucao -> funcao Python (codigo independente do gerador de C)."""

    def __init__(self):
        self.prontas = {}

    def __call__(self, e):
        if e not in self.prontas:
            f = FICHA.findall(e) + ['']
            v, p = self._soma(f, 0)
            assert f[p] == '', e
            self.prontas[e] = eval(f'lambda m, r: ({v}) & 0xffffffff', {'desl': desl, 'S': S, 'divide': divide})
        return self.prontas[e]

    def _soma(self, f, p):
        a, p = self._um(f, p)
        while f[p] in ('+', '-', '*', '&', '|', '^', '<<', '>>', '>>s', '<<s', '+c', '-c'):
            o = f[p]
            b, p = self._um(f, p + 1)
            if o[0] in '<>':
                a = f"desl({a}, {'-' if o[0] == '>' else ''}{b}, {o[-1] == 's'})"
            elif o in ('+c', '-c'):
                a = f"({a} {o[0]} {b} {o[0]} {'m.carry' if o == '+c' else '(1 - m.carry)'} & 0xffffffff)"
            else:
                a = f'({a} {o} {b} & 0xffffffff)'
        return a, p

    def _um(self, f, p):
        t = f[p]
        if t == '(':
            v, p = self._soma(f, p + 1)
            return v, p + 1
        if t in ('-', '~'):
            v, p = self._um(f, p + 1)
            return f'({t}{v} & 0xffffffff)', p
        if t[0] == '(':
            v, p = self._um(f, p + 1)
            return (f'(S({v}, {t[2:-1]}) & 0xffffffff)' if t[1] == 's' else f'({v} & {(1 << int(t[2:-1])) - 1})'), p
        if t == '&':
            v, q = self._soma(f, p + 3)
            return f"(r['FP'] + {v} & 0xffffffff)", q + 1
        if f[p + 1] == '[':
            v, q = self._soma(f, p + 2)
            n = int(t[1:])
            return (f'm.le({v}, {n // 8})' if t[0] == 'u' else f'(S(m.le({v}, {n // 8}), {n}) & 0xffffffff)'), q + 1
        if t[0].isdigit():
            return str(int(t, 0) & M), p + 1
        return f"r['{t}']", p + 1


def divide(a, b):
    b = S(b)
    if not b:
        return 0, 0
    q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    return q & M, a - q * b & M


class Emulador:
    """Executa as instrucoes originais: 16 registradores, pilha, transporte e os dois acumuladores de 72 bits."""
    val = Tradutor()

    def __init__(self, p, ram=b'', chama=None):
        self.p, self.ram, self.chama = p, ram, chama
        if not hasattr(p, 'onde'):
            p.onde = {pc: n for n, (pc, _, _) in enumerate(p.ins)}
        self.mem, self.carry, self.passos, self.limite, self.vistos = {}, 0, 0, M, set()
        self.r = dict.fromkeys(R[:16] + ['SP', 'Div', 'Div.resto', 'rFlags'], 0)
        self.acc = {'rMAC': 0, 'r15': 0}

    def le(self, e, n):
        e &= M
        if e + n <= len(self.ram) and not any(e + k in self.mem for k in range(n)):
            return int.from_bytes(self.ram[e:e + n], 'little')
        v = 0
        for k in range(n):
            a = e + k & M
            b = self.mem.get(a)
            if b is None:
                b = self.ram[a] if a < len(self.ram) else self.p.dados[a - FLASH] if 0 <= a - FLASH < len(self.p.dados) else 0
            v |= b << 8 * k
        return v

    def grava(self, e, n, v):
        for k in range(n):
            self.mem[e + k & M] = v >> 8 * k & 255

    def poe(self, reg, v):
        if reg == '0':
            return
        self.r[reg] = v
        if reg in self.acc:
            self.acc[reg] = S(v) << 32

    def poe72(self, reg, x):
        self.acc[reg] = S(x, 72)
        self.r[reg] = x >> 32 & M

    def atribui(self, i):
        r, t = self.r, i.txt
        x = i.extra.get('acc')
        if x:
            if x[0] == 'inteiro':
                self.poe72('rMAC', r[R[x[3]]])
                return self.acc['rMAC']
            if x[0] == 'desloca':
                _, D, A, v, arit = x
                D = 1 if D == 14 else D
                a = self.acc[R[A]] if A in (1, 15) else S(r[R[A]]) << 32
                a = (a & M72) << v if v >= 0 else (a if arit else a & M72) >> -v
                if D in (1, 15):
                    self.poe72(R[D], a)
                else:
                    self.poe(R[D], a >> 32 & M)
                return S(a, 72) if v or D in (1, 15) else S(r[R[D]])
            reg, parte = 'r15' if x[1] else 'rMAC', (64, 32, 0)[x[2]]
            a = self.acc[reg] & M72
            if x[0] == 'grava':
                v = S(a >> 64, 8) & M if parte == 64 else a >> parte & M
                self.grava(self.val(f"&{x[3][4:]}" if 'FP ' not in x[3] else x[3][4:-1])(self, r), 4, v)
                return v
            v = r[R[x[3]]] if x[0] == 'poe' else self.val(x[3])(self, r)
            if parte == 32:  # rMAC12: leva o sinal para a parte alta
                self.poe72(reg, S(v) << 32 | a & M)
                return S(r[reg])
            v &= 255 if parte == 64 else M
            self.poe72(reg, a & ~((255 if parte == 64 else M) << parte) | v << parte)
            return S(r[reg])
        m = re.match(r'rMAC (\+?=) (\w+) \* (\w+) \((\w)(\w)\)$', t)
        if m:
            a, b = (S(r[q]) if s == 'S' else r[q] for q, s in ((m.group(2), m.group(4)), (m.group(3), m.group(5))))
            self.poe72('rMAC', a * b * 2 + (self.acc['rMAC'] if m.group(1) == '+=' else 0))
            return self.acc['rMAC']
        m = re.match(r'(\w+) = (rMAC|r15) (<<s?|>>s?) (\w+)$', t)
        if m:
            k, a = int(m.group(4), 0), self.acc[m.group(2)]
            a = (a & M72) << k if m.group(3)[0] == '<' else (a if m.group(3)[-1] == 's' else a & M72) >> k
            self.poe72(m.group(1), a) if m.group(1) in self.acc else self.poe(m.group(1), a >> 32 & M)
            return S(a, 72) if m.group(1) in self.acc else S(r[m.group(1)])
        e, o, d = re.match(r'(\w+\[.*?\]|\w+) (\+?=) (.*)', t).groups()
        if e == 'Div':
            a, b = d.split(' / ')
            a = S(self.acc['rMAC'], 64) if a == 'rMAC' else S(r[a])  # com rMAC, dividendo de 64 bits
            r['Div'], r['Div.resto'] = divide(a, r[b])
            return 0
        d = re.sub(r' & (0x4000|0x1fff)$', r' & \1', d)
        novo = self.carry
        if muda_carry(i):
            q = re.match(r'(\w+) ([+-])(c?) (\w+)$', d)
            if q:
                a, b = self.val(q.group(1))(self, r), self.val(q.group(4))(self, r)
                c = self.carry if q.group(3) else q.group(2) == '-'
                novo = (a + (b if q.group(2) == '+' else b ^ M) + c) >> 32
            else:
                a = r[d.split()[0].strip('-')]
                novo = a >> 31 if '<<' in d else int(a == 0)
        v = r['SP'] if d == 'SP' else self.val('r8' if d == 'u32[I0]' else d)(self, r) if d != 'u32[I0]' else self.le(self.i0, 4)
        self.carry = novo
        if o == '+=':
            v = v + r[e] & M
        q = re.fullmatch(r'u(8|16|32)\[(.*)\]', e)
        if q:
            self.grava(self.val(q.group(2))(self, r), int(q.group(1)) // 8, v)
        elif e == 'I0':
            self.i0 = v
        else:
            self.poe(e, v)
        return S(v)

    def executa(self, inicio):
        r, p, val = self.r, self.p, self.val
        salvo, entrada, abriu = dict(r), r['SP'], False
        n, flag, lacos = p.onde[inicio], None, []
        while True:
            pc, _, i = p.ins[n]
            self.passos += 1
            if self.passos > self.limite:
                raise Demorou
            self.vistos.add(pc)
            prox, t, tipo = n + 1, i.txt, i.tipo
            pode = 'cond' not in i.extra or CONDS[COND[i.extra['cond']]](flag[0] & M, flag[1])
            if not pode:
                pass
            elif tipo == 'retorno' or tipo == 'retorno_se' and CONDS[i.cond](flag[0] & M if abs(flag[0]) <= M else self.topo72(flag[0]), flag[1]):
                r.update({k: salvo[k] for k in ('r4', 'r5', 'r6', 'r7', 'r8', 'r9', 'FP')})
                return
            elif tipo == 'retorno_se':
                pass
            elif tipo == 'prologo':
                if not abriu:
                    r['FP'], abriu = r['SP'], True
                r['SP'] += i.extra['pilha']
            elif tipo == 'epilogo':
                r['SP'] = entrada
            elif tipo == 'cmp':
                q = re.match(r'testa (\w+) -c (\w+)$', t)
                if q:  # continuacao de uma comparacao de 64 bits
                    a, b = val(q.group(1))(self, r), val(q.group(2))(self, r) + 1 - self.carry
                else:
                    a, b = (val(x)(self, r) for x in i.extra['cmp'])
                self.carry = int(a >= b)
                q = re.match(r'testa (\w+) ([+-]) (\w+)$', t)
                if q and q.group(2) == '+':
                    self.carry = val(q.group(1))(self, r) + val(q.group(3))(self, r) >> 32
                flag = a, b
            elif tipo == 'salto':
                if i.cond == 'sempre' or i.extra.get('sinal') or CONDS[i.cond](flag[0] & M if abs(flag[0]) <= M else self.topo72(flag[0]), flag[1]):
                    if i.alvo in p.funcoes and i.alvo != inicio:  # salto para outra funcao = chamada e retorno
                        self.chama(self, i.alvo, i)
                        r.update({k: salvo[k] for k in ('r4', 'r5', 'r6', 'r7', 'r8', 'r9', 'FP')})
                        return
                    prox = p.onde[i.alvo]
            elif tipo == 'laco':
                lacos.append([p.onde[i.alvo], n + 1, r['r10']])
                if not r['r10']:
                    lacos.pop()
                    prox = p.onde[i.alvo]
            elif tipo == 'salta_reg':
                alvo = val(t.split('*')[1])(self, r)
                if alvo - 1 not in p.onde or alvo - 1 - inicio > 0x8000 or alvo - 1 < inicio:
                    raise ValueError('destino')
                prox = p.onde[alvo - 1]
            elif tipo in ('chamada', 'chama_reg'):
                alvo = i.alvo if tipo == 'chamada' else val(t.split('*')[1])(self, r)
                if tipo == 'chamada' and alvo == 0xC:
                    if r['r2'] > 0x4000:
                        raise Demorou
                    b = [self.le(r['r1'] + k, 1) for k in range(r['r2'])]
                    for k, x in enumerate(b):
                        self.grava(r['r0'] + k, 1, x)
                else:
                    self.chama(self, alvo, i)
                flag = None
            elif t.startswith('empilha '):
                for x in t[8:].split(', '):
                    self.grava(r['SP'], 4, val(x)(self, r))
                    r['SP'] = r['SP'] + 4 & M
            elif t.startswith('SP '):
                if t == 'SP = desempilha':
                    r['SP'] = self.le(r['SP'] - 4, 4)
                else:
                    v = val(t.split('= ')[1])(self, r)
                    r['SP'] = r['SP'] + (v if '+' in t else -v) & M
            elif t and t != 'nada':
                c = re.match(r'se \((.+?)\) (.*)', t)
                if c:
                    if CONDS[c.group(1)](flag[0] & M, flag[1]):
                        i = type(i)(c.group(2), i.dst, i.src)
                        self.atribui(i)
                else:
                    if not i.certo:
                        raise ValueError(t)
                    v = self.atribui(i)
                    if muda_flags(i) or 'acc' in i.extra and i.extra['acc'][0] != 'grava':
                        flag = v & M if abs(v) <= M else self.topo72(v), 0
            while lacos and prox == lacos[-1][0]:
                lacos[-1][2] -= 1
                if lacos[-1][2] > 0:
                    prox = lacos[-1][1]
                    break
                lacos.pop()
                r['r10'] = 0
            n = prox

    @staticmethod
    def topo72(v):
        return 0 if v == 0 else 1 if v > 0 else M


from kalimba import COND  # noqa: E402

APOIO = r'''
#include <setjmp.h>
#include <signal.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>
u32 reg_[4096][14], nreg_, semente_;
static sigjmp_buf volta_;
static u32 mist_(u32 x) { x = (x ^ x >> 16) * 0x45D9F3Bu; x = (x ^ x >> 16) * 0x45D9F3Bu; return x ^ x >> 16; }
u32 falsa_(u32 e, u32 n, u32 a, u32 b, u32 c, u32 d) {
    u32 v[4] = {a, b, c, d};
    if (nreg_ >= 4096) siglongjmp(volta_, 2);
    u32 *q = reg_[nreg_++];
    q[0] = e; q[1] = SP;
    for (u32 k = 0; k < 4; k++) q[2 + k] = k < n ? v[k] : 0;
    for (u32 k = 0; k < TOPO; k++) q[6 + k] = U32(SP - 4 * (k + 1));
    u32 h = mist_(semente_ + nreg_ * 977);
    if (n && a < RAM - 4) U32(a) = mist_(h + 9);
#define SORTEIA_(k) (mist_(h + 100 + k) % 3 ? mist_(h + k) % (mist_(h + 50 + k) % 2 ? 4 : RAM) : mist_(h + k))
    ret_rMAC = SORTEIA_(1); ret_r1 = SORTEIA_(3); ret_r2 = SORTEIA_(4); ret_r3 = SORTEIA_(5);
    return SORTEIA_(2);
}
void parar(const char *m) { siglongjmp(volta_, 3); }
static void alarme_(int s) { siglongjmp(volta_, 4); }
int roda(u32 k, u32 a, u32 b, u32 c, u32 d, u32 sp, u32 sem, u32 *saida) {
    struct itimerval t = {{0, 0}, {0, 300000}}, z = {{0, 0}, {0, 0}};
    signal(SIGALRM, alarme_);
    SP = sp; nreg_ = 0; semente_ = sem;
    int e = sigsetjmp(volta_, 1);
    if (!e) {
        setitimer(ITIMER_REAL, &t, 0);
        saida[0] = FUNCOES[k].f(a, b, c, d);
        saida[1] = ret_r1; saida[2] = ret_rMAC;
    }
    setitimer(ITIMER_REAL, &z, 0);
    return e;
}
u8 *memoria(void) { return M; }
'''


def sorteia(h, k, ram):
    x = mistura(h + k)
    return x if mistura(h + 100 + k) % 3 == 0 else x % (4 if mistura(h + 50 + k) % 2 else ram)


def ram_aleatoria(g):
    ram, n = CFG['ram'], CFG['ram'] // 4
    v = [g.choice((0, 1, g.randrange(8), g.randrange(256), g.randrange(ram) & ~3, g.randrange(ram) & ~3, g.getrandbits(32))) for _ in range(n)]
    return struct.pack(f'<{n}I', *v)


def compila(p, d, pasta):
    fonte = os.path.join(pasta, 'teste.c')
    d.gera(fonte)
    t = open(fonte).read().replace('#include "kalimba.h"\n', '#include "kalimba.h"\nu32 falsa_(u32, u32, u32, u32, u32, u32);\n'
                                   '#define FALSA(e, n, a, b, c, d) falsa_(e, n, a, b, c, d)\n', 1)
    open(fonte, 'w').write(t + APOIO)
    apoio = open(os.path.join(AQUI, 'pc', 'kalimba.c')).read()
    k = apoio.index('void parar(')
    open(os.path.join(pasta, 'apoio.c'), 'w').write(apoio[:k] + apoio[apoio.index('funcao_t procura('):])
    so = os.path.join(pasta, 'teste.so')
    subprocess.run(['gcc', '-std=gnu11', '-O1', '-w', '-fwrapv', '-shared', '-fPIC', f"-DRAM={CFG['ram']}", f"-DTOPO={CFG['topo']}",
                    '-I', os.path.join(AQUI, 'pc'), fonte, os.path.join(pasta, 'apoio.c'), '-o', so], check=True)
    return so


def testa(lote):
    p, d, so, pasta, rodadas = GLOBAL
    L = ctypes.CDLL(so)
    L.memoria.restype = ctypes.c_void_p
    assert L.inicia(os.path.join(pasta, 'flash.bin').encode()) == 0
    base = L.memoria()
    reg, nreg, saida = ((ctypes.c_uint32 * 14) * 4096).in_dll(L, 'reg_'), ctypes.c_uint32.in_dll(L, 'nreg_'), (ctypes.c_uint32 * 3)()
    sp = ctypes.c_uint32.in_dll(L, 'SP')
    tam, res = CFG['ram'], []
    funcs = list(p.funcoes.values())
    g = random.Random(5)
    rams = [ram_aleatoria(g) for _ in range(6)]
    for k in lote:
        f, vistos, ok, motivo, erro = funcs[k], set(), 0, collections.Counter(), None
        for s in [*range(rodadas), -1, -2, -3]:  # as negativas so para quem nao terminou nenhuma vez
            if s < 0 and (ok or erro):
                break
            g = random.Random(k * 1000 + s + 3)
            ram, sem = rams[s % len(rams)], g.getrandbits(31)
            a = [g.choice((0, 1, g.randrange(16), g.randrange(256), g.randrange(tam), g.randrange(tam) & ~3, g.getrandbits(32))) for _ in range(4)]
            regs = []

            def chama(m, alvo, i):
                n = d.n_args(i)
                r = m.r
                if len(regs) >= 4000:
                    raise Demorou
                v = [r[f'r{q}'] if q < n else 0 for q in range(4)]
                regs.append((alvo, r['SP'], *v, *(m.le(r['SP'] - 4 * (q + 1), 4) for q in range(CFG['topo']))))
                h = mistura(sem + len(regs) * 977)
                if n and v[0] < tam - 4:
                    m.grava(v[0], 4, mistura(h + 9))
                for q, nome in enumerate(('rMAC', 'r0', 'r1', 'r2', 'r3')):
                    m.poe(nome, sorteia(h, q + 1, tam))
                m.carry, m.r['Div'], m.r['Div.resto'] = 0, 0xBAD, 0xBAD
            m = Emulador(p, ram, chama)
            m.r.update(r0=a[0], r1=a[1], r2=a[2], r3=a[3], SP=CFG['sp'], FP=CFG['sp'], rMAC=0)
            for q in range(4, 11):
                m.r[f'r{q}'] = 0xE0000000 + q  # lixo: ninguem deve depender disso
            m.limite = CFG['passos'] * (1 if s >= 0 else 500 if s == -3 else 60)
            try:
                m.executa(f.inicio)
            except Demorou:
                motivo['demorou'] += 1
                continue
            except ValueError as x:
                motivo[str(x)] += 1
                continue
            vistos |= m.vistos
            ctypes.memmove(base, ram, tam)
            e = L.roda(k + 1, *a, CFG['sp'], sem, saida)
            c = ctypes.string_at(base, tam)
            esp = bytearray(ram)
            fora = {}
            for x, v in m.mem.items():
                if x < tam:
                    esp[x] = v
                else:
                    fora[x] = v
            dif = None
            chamadas = [tuple(reg[q]) for q in range(min(nreg.value, 4096))]
            if e:
                dif = {2: 'chamadas demais', 3: 'parou', 4: 'nao terminou'}[e]
            elif chamadas != regs:
                q = next((q for q, (x, y) in enumerate(zip(chamadas, regs)) if x != y), min(len(chamadas), len(regs)))
                dif = f'chamada {q}: C {[hex(x) for x in chamadas[q]] if q < len(chamadas) else None} original {[hex(x) for x in regs[q]] if q < len(regs) else None}'
            elif 2 in d.saem[f.inicio] and saida[0] != m.r['r0']:
                dif = f"devolve C {saida[0]:x} original {m.r['r0']:x}"
            elif 3 in d.saem[f.inicio] and saida[1] != m.r['r1']:
                dif = f"devolve r1 C {saida[1]:x} original {m.r['r1']:x}"
            elif 1 in d.saem[f.inicio] and saida[2] != m.r['rMAC']:
                dif = f"devolve rMAC C {saida[2]:x} original {m.r['rMAC']:x}"
            elif sp.value != m.r['SP']:
                dif = f"SP C {sp.value:x} original {m.r['SP']:x}"
            elif c != esp:
                q = next(q for q in range(tam) if c[q] != esp[q])
                dif = f'memoria {q:x}: C {c[q]:x} original {esp[q]:x}'
            else:
                for x, v in fora.items():
                    if ctypes.c_uint8.from_address(base + x).value != v:
                        dif = f'memoria {x:x}: C {ctypes.c_uint8.from_address(base + x).value:x} original {v:x}'
                        break
            for x in fora:  # devolve a flash e o resto ao estado inicial
                ctypes.c_uint8.from_address(base + x).value = p.dados[x - FLASH] if 0 <= x - FLASH < len(p.dados) else 0
            if dif:
                erro = erro or f'entrada {[hex(x) for x in a]} rodada {s}: {dif}'
            else:
                ok += 1
        tot = [pc for pc, _, i in f.ins]
        res.append((f.inicio, ok, erro, len(set(tot)), len(vistos & set(tot)), dict(motivo)))
    return res


def carrega_gerador():
    e = importlib.util.spec_from_file_location('dec', os.path.join(AQUI, '6_decompilar.py'))
    m = importlib.util.module_from_spec(e)
    e.loader.exec_module(m)
    return m


if __name__ == '__main__':
    p = Programa(sys.argv[1], sys.argv[2])
    d = carrega_gerador().Decompilador(p, teste=True)
    with tempfile.TemporaryDirectory() as pasta:
        so = compila(p, d, pasta)
        open(os.path.join(pasta, 'flash.bin'), 'wb').write(p.dados)
        GLOBAL = p, d, so, pasta, int(sys.argv[3]) if len(sys.argv) > 3 else CFG['rodadas']
        n = len(p.funcoes)
        with multiprocessing.get_context('fork').Pool() as pool:
            res = [x for l in pool.imap_unordered(testa, [range(k, min(k + 40, n)) for k in range(0, n, 40)]) for x in l]
    res.sort()
    ruins = [x for x in res if x[2]]
    zero = [x for x in res if not x[2] and not x[1]]
    print(p.versao, 'funcoes', n, 'iguais', sum(1 for x in res if x[1] and not x[2]), 'diferentes', len(ruins), 'nao testadas', len(zero),
          'execucoes iguais', sum(x[1] for x in res), f'instrucoes percorridas {100 * sum(x[4] for x in res) / sum(x[3] for x in res):.1f}%')
    q = int(sys.argv[4]) if len(sys.argv) > 4 else 5
    for x in ruins[:q]:
        print(f'  {x[0]:06x} {x[1]} ok; {x[2]}')
    for x in zero[:q]:
        print(f'  nao testada {x[0]:06x} {x[5]}')
