"""Extrai o sistema de arquivos da particao 7 (avisos sonoros, configuracao, modulos de audio)."""
import gzip, os, struct, sys

particao, saida = sys.argv[1:3]
d = open(particao, 'rb').read()
os.makedirs(saida, exist_ok=True)
total = struct.unpack_from('<H', d, 8)[0]
n = 0
for i in range(total):
    nome_em, inicio, tamanho = struct.unpack_from('<III', d, 12 + 12 * i)
    if nome_em >> 31 or nome_em >= len(d):  # bit alto = diretorio
        continue
    t = struct.unpack_from('<H', d, nome_em)[0]
    nome = os.path.basename(d[nome_em + 2:nome_em + 2 + t].decode('latin1'))
    dados = d[inicio:inicio + tamanho]
    if not nome or not dados:
        continue
    if nome == 'config_definition.gz':
        nome, dados = 'config_definition.xml', gzip.decompress(dados)
    with open(os.path.join(saida, nome), 'wb') as f:
        f.write(dados)
    n += 1
print(os.path.basename(particao), 'arquivos extraidos:', n)
