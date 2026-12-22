"""Mede a coerencia do decodificador: instrucoes sem significado, alvos de salto e uso de registradores."""
import collections, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from programa import Programa

p = Programa(sys.argv[1], sys.argv[2])
tot = inc = 0
falta = collections.Counter()
ruim = checadas = 0
alvos = bons = 0
exemplos = []
for f in p.funcoes.values():
    ini = {pc for pc, _, _ in f.ins}
    defs = {1, 2, 3, 4, 5, 14, 13, 0, 16, 17, 18, 19}
    lido = False
    for n, (pc, w, i) in enumerate(f.ins):
        tot += len(w)
        if not i.certo:
            inc += len(w)
            falta[('%04x' % (w[-1] & 0xFFF0 if len(w) > 1 else w[-1] & 0xFFC0), len(w) - 1)] += 1
        if i.tipo in ('salto', 'laco'):
            alvos += 1
            bons += i.alvo in ini or i.alvo in p.funcoes or i.alvo == f.fim
        if not lido and n < 40:  # so o trecho inicial, antes de qualquer salto
            for s in i.src:
                if s not in defs and s >= 6:
                    lido = True
                    exemplos.append((f.nome, i.txt))
                    break
            defs |= set(i.dst)
            if i.tipo in ('salto', 'retorno'):
                n = 99
                defs |= set(range(16))
    checadas += f.prologo
    ruim += lido and f.prologo
print(p.versao, 'funcoes', len(p.funcoes), 'sem significado confirmado %.1f%%' % (100 * inc / tot),
      'saltos em alvo valido %.1f%%' % (100 * bons / alvos), 'leem registrador salvo antes de definir %d de %d' % (ruim, checadas))
if len(sys.argv) > 3:
    print(falta.most_common(40))
    print(exemplos[:25])
