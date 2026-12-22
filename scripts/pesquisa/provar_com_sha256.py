"""Prova do decodificador: executa o SHA-256 que existe dentro do firmware e compara com o do Python.
Uso: provar_com_sha256.py particoes"""
import hashlib, importlib.util, os, struct, sys
AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, AQUI)
from kalimba import FLASH, R, muda_flags, sx
from programa import Programa

e = importlib.util.spec_from_file_location('ver', os.path.join(AQUI, '7_verificar.py'))
ver = importlib.util.module_from_spec(e)
e.loader.exec_module(ver)
M = 0xFFFFFFFF


class Emulador(ver.Maquina):
    def __init__(self, p):
        super().__init__(0)
        self.p, self.passos = p, 0
        self.ins = {pc: (n, i) for n, (pc, w, i) in enumerate(p.ins)}
        self.r['FP'] = 0x100000

    def byte(self, e):
        e &= M
        if e in self.mem:
            return self.mem[e]
        if FLASH <= e < FLASH + len(self.p.dados):
            return self.p.dados[e - FLASH]
        raise ValueError(f'leitura de memoria nunca escrita: {e:#x}')

    def cond(self, c, a, b):
        sa, sb = sx(a, 32), sx(b, 32)
        return {'==': a == b, '!=': a != b, '<u': a < b, '>=u': a >= b, '>u': a > b, '<=u': a <= b,
                '<': sa < sb, '>=': sa >= sb, '>': sa > sb, '<=': sa <= sb, 'neg': sa < 0, 'pos': sa >= 0, 'sempre': True}[c]

    def executa(self, pc):
        salvo, fp = dict(self.r), self.r['FP']
        self.r['FP'] = fp + 0x2000
        n, flag, lacos = self.ins[pc][0], None, []
        while True:
            pc, _, i = self.p.ins[n]
            self.passos += 1
            prox, t = n + 1, i.txt
            if i.tipo == 'retorno':
                self.r.update({k: salvo[k] for k in ('r4', 'r5', 'r6', 'r7', 'r8', 'r9', 'FP')})
                return
            if i.tipo == 'cmp':
                flag = tuple(self.valor(x) for x in i.extra['cmp'])
            elif i.tipo == 'salto':
                if i.cond == 'sempre' or self.cond(i.cond, *flag):
                    prox = self.ins[i.alvo][0]
            elif i.tipo == 'laco':
                lacos.append([self.ins[i.alvo][0], n + 1, self.r['r10']])
            elif i.tipo == 'chamada':
                if i.alvo == 0xC:  # copia em modo 32 bits
                    b = [self.byte(self.r['r1'] + k) for k in range(self.r['r2'])]
                    self.mem.update({self.r['r0'] + k & M: x for k, x in enumerate(b)})
                else:
                    self.executa(i.alvo)
            elif i.tipo == 'op' and t and t != 'nada' and not t.startswith(('SP ', 'empilha')):
                if not i.certo or 'cond' in i.extra:
                    raise ValueError(f'{pc:06x} {t}')
                self.atribui(t)
                if muda_flags(i):
                    flag = (self.r[R[i.dst[0]]], 0)
            while lacos and prox == lacos[-1][0]:
                lacos[-1][2] -= 1
                if lacos[-1][2] > 0:
                    prox = lacos[-1][1]
                    break
                lacos.pop()
            n = prox


for v in ('1.7.0', '1.4.0'):
    p = Programa(sys.argv[1], v)
    h0 = p.dados.find(struct.pack('<4I', 0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A))
    f = next(f for f in p.funcoes.values() if any(i.ptr == FLASH + h0 for _, _, i in f.ins))
    for msg in (b'', b'abc', bytes(range(55)), b'x' * 56, b'EJEAS V6 PRO+ ' * 20):
        m = Emulador(p)
        for k, x in enumerate(msg):
            m.mem[0x20000 + k] = x
        m.r.update(r0=0x20000, r1=len(msg), r2=0x30000)
        m.executa(f.inicio)
        saida = bytes(m.byte(0x30000 + k) for k in range(32))
        print(v, f'{f.inicio:06x}', f'{len(msg):3d} bytes', f'{m.passos:6d} instrucoes', saida.hex()[:16],
              'IGUAL' if saida == hashlib.sha256(msg).digest() else 'DIFERENTE')
