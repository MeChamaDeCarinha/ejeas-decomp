"""Carrega a particao do aplicativo e separa instrucoes, funcoes, textos e chamadas."""
import bisect, collections, re, struct
from dataclasses import dataclass, field
from kalimba import FLASH, decodificar

PREFIXO = 15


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
        self.textos = {m.start(): m.group()[:-1].decode() for m in
                       re.finditer(rb'(?<=\x00)[\x20-\x7e\n\r\t]{3,}\x00', d) if m.start() >= self.fim_codigo}
        self._varrer()
        self._funcoes()
        self._nomes()

    def _varrer(self):
        self.ins, i, n = [], 0x80 // 2, self.fim_codigo // 2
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
        inicios, anterior = {0x80}, None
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
        ins = {pc: (i, pc + 2 * len(w)) for pc, w, i in ultima.ins}
        vistos, fila = set(), [ultima.inicio]
        while fila:
            pc = fila.pop()
            if pc not in ins or pc in vistos:
                continue
            vistos.add(pc)
            i, prox = ins[pc]
            if i.tipo == 'salto':
                fila.append(i.alvo)
            if i.tipo not in ('retorno', 'salta_reg') and not (i.tipo == 'salto' and i.cond == 'sempre'):
                fila.append(prox)
        ultima.fim = ins[max(vistos)][1]
        ultima.ins = [x for x in ultima.ins if x[0] < ultima.fim]
        for f in self.funcoes.values():
            for _, _, i in f.ins:
                if i.tipo == 'chamada' and i.alvo in self.funcoes:
                    self.funcoes[i.alvo].chamada_por.add(f.inicio)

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
