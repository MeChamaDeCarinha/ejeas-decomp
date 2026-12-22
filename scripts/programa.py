"""Carrega a particao do aplicativo e separa instrucoes, funcoes, textos e chamadas."""
import bisect, collections, re, struct
from dataclasses import dataclass, field
from kalimba import FLASH, Ins, decodificar, expandir

PREFIXO = 15
# antes de 0x8c: partida e copia de memoria em modo de 32 bits, e um cabecalho.
# 0x286 = continuacao da partida, 0x31a = parada, 0x31c = rotina logo depois dela: nenhuma chamada comum aponta para elas
INICIO, PARTIDA = 0x8C, {0x286, 0x31A, 0x31C}


@dataclass
class Funcao:
    inicio: int
    fim: int
    ins: list = field(default_factory=list)
    nome: str = ''
    chamada_por: set = field(default_factory=set)
    prologo: bool = False


class Programa:
    def __init__(self, particoes, versao):
        self.versao = versao
        self.dados = open(f"{particoes}/p9_{versao.replace('.', '')}.bin", 'rb').read()
        d = self.dados
        self.fim_codigo = min(m.start() for m in re.finditer(rb'(?:[\x20-\x7e\n]{8,}\x00){4}', d)) & ~1
        self.h = struct.unpack('<%dH' % (len(d) // 2), d[:len(d) // 2 * 2])
        while self.h[self.fim_codigo // 2 - 1] != 0x4CD8:  # depois do ultimo retorno so ha tabelas
            self.fim_codigo -= 2
        self.textos = {m.start(): m.group()[:-1].decode() for m in
                       re.finditer(rb'(?<=\x00)[\x20-\x7e\n\r\t]{3,}\x00', d) if m.start() >= self.fim_codigo}
        self._varrer()
        self._funcoes()
        for f in self.funcoes.values():
            i = f.ins[0][2]
            if re.match(r'empilha r[4-9]\b', i.txt):  # na entrada, e o registrador do chamador sendo salvo
                i.tipo, i.src, i.extra = 'prologo', (), {'pilha': 4 * (i.txt.count(',') + 1)}
                pares, i.txt = i.txt.replace('empilha', 'desempilha'), 'salva registradores'
                for _, _, j in f.ins:
                    if j.txt == pares:
                        j.txt, j.tipo, j.dst = 'restaura registradores', 'epilogo', ()
            f.ins = expandir(self._cauda(f))
        self._nomes()

    def _cauda(self, f):
        """Salto direto para o comeco de outra funcao = chamada e retorno."""
        saida = []
        for pc, w, i in f.ins:
            if i.tipo == 'salto' and i.cond == 'sempre' and i.alvo in self.funcoes and i.alvo != f.inicio:
                self.funcoes[i.alvo].chamada_por.add(f.inicio)
                saida += [(pc, w, Ins('', (2, 3), (), 'chamada', i.alvo)), (pc, w, Ins('retorna', tipo='retorno'))]
            else:
                saida.append((pc, w, i))
        return saida

    def _varrer(self):
        self.ins, i, n = [], INICIO // 2, self.fim_codigo // 2
        while i < n:
            j = i
            while j < n - 1 and self.h[j] >> 12 == PREFIXO and j - i < 4:
                j += 1
            w = self.h[i:j + 1]
            self.ins.append((i * 2, w, decodificar(w, i * 2)))
            i = j + 1

    def _funcoes(self):
        pcs = {pc for pc, _, _ in self.ins}
        alvos = collections.Counter(i.alvo for _, _, i in self.ins if i.tipo == 'chamada' and i.alvo in pcs)
        inicios, anterior = {INICIO} | PARTIDA, None
        for pc, w, i in self.ins:
            depois = anterior in ('retorno', 'salta_reg') or anterior == 'nada'
            if i.tipo == 'prologo' and depois or pc in alvos and (alvos[pc] > 1 or depois or i.tipo == 'prologo'):
                inicios.add(pc)
            anterior = 'nada' if i.txt == 'nada' and anterior in ('retorno', 'nada') else i.tipo
        L = sorted(inicios)
        self.funcoes = {a: Funcao(a, b) for a, b in zip(L, L[1:] + [self.fim_codigo])}
        for t in self.ins:
            f = self.funcoes[L[bisect.bisect_right(L, t[0]) - 1]]
            f.ins.append(t)
            f.prologo |= t[0] == f.inicio and t[2].tipo == 'prologo'
        # depois da ultima funcao vem codigo de 32 bits e dados: corta no fim do trecho alcancavel
        ultima = self.funcoes[L[-1]]
        fim = max(self._alcanca(ultima, ultima.inicio))
        ultima.ins = [x for x in ultima.ins if x[0] <= fim]
        ultima.fim = fim + 2 * len(ultima.ins[-1][1])
        self._partir()
        for f in self.funcoes.values():
            for _, _, i in f.ins:
                if i.tipo == 'chamada' and i.alvo in self.funcoes:
                    self.funcoes[i.alvo].chamada_por.add(f.inicio)

    def tabela(self, f, n):
        """Destinos do salto por registrador na posicao n, lidos da tabela na flash."""
        for _, _, j in reversed(f.ins[max(0, n - 4):n]):
            m = re.search(r'u32\[(r\w+) \+ (0x78\w+)\]', j.txt)
            if m:
                o, alvos = int(m.group(2), 16) - FLASH, []
                while o + 4 <= len(self.dados) and len(alvos) < 512:
                    v = struct.unpack_from('<I', self.dados, o)[0]
                    if not v & 1 or not f.inicio <= v - 1 < f.fim:
                        break
                    alvos.append(v - 1)
                    o += 4
                return alvos
        return []

    def _alcanca(self, f, inicio):
        """Enderecos de f a que se chega a partir de inicio."""
        onde = {pc: n for n, (pc, _, _) in enumerate(f.ins)}
        vistos, fila = set(), [inicio]
        while fila:
            pc = fila.pop()
            if pc not in onde or pc in vistos:
                continue
            vistos.add(pc)
            n = onde[pc]
            i = f.ins[n][2]
            if i.tipo == 'salto':
                fila.append(i.alvo)
            if i.tipo == 'salta_reg':
                fila += self.tabela(f, n)
            if i.tipo not in ('retorno', 'salta_reg') and not (i.tipo == 'salto' and i.cond == 'sempre') and n + 1 < len(f.ins):
                fila.append(f.ins[n + 1][0])
        return vistos

    def _partir(self):
        """Codigo depois de um retorno, que a funcao nao alcanca e que nao volta para ela, e outra funcao."""
        fila = [f for f in self.funcoes.values() if f.inicio >= 0x400]
        while fila:
            f = fila.pop()
            v = self._alcanca(f, f.inicio)
            n = next((n for n, (pc, _, i) in enumerate(f.ins) if pc not in v and i.txt != 'nada'), None)
            if n is None or max(v) > f.ins[n][0] or min(self._alcanca(f, f.ins[n][0])) < f.ins[n][0]:
                continue
            a = f.ins[n][0]
            g = self.funcoes[a] = Funcao(a, f.fim, f.ins[n:], prologo=f.ins[n][2].tipo == 'prologo')
            f.fim, f.ins = a, f.ins[:n]
            fila.append(g)
        self.funcoes = dict(sorted(self.funcoes.items()))

    def texto(self, ptr):
        return self.textos.get(ptr - FLASH) if ptr is not None else None

    def _nomes(self):
        log = collections.Counter()  # quem mais e chamada logo depois de empilhar um texto
        for f in self.funcoes.values():
            for (_, _, a), (_, _, b) in zip(f.ins, f.ins[1:]):
                if b.tipo == 'chamada' and a.txt.startswith('empilha 0x78') and self.texto(a.ptr):
                    log[b.alvo] += 1
        for f in self.funcoes.values():
            f.nome = f'func_{f.inicio:06x}'
            for _, _, i in f.ins:
                t = self.texto(i.ptr)
                n = '_'.join(re.findall(r'[A-Za-z0-9]+', re.sub(r'%\w+', '', t)))[:40] if t else ''
                n = re.sub(r'^(0x|[0-9_])+', '', n)
                if len(n) > 4:
                    f.nome = f'{n}__{f.inicio:06x}'
                    break
        if log:
            self.funcoes[log.most_common(1)[0][0]].nome = 'log_printf'
