"""Junta a particao 9 remontada com o resto do arquivo de atualizacao e compara com o original.

  10_empacotar.py original.bin app_novo.bin rotulos.txt simbolos.txt longas.txt saida.bin
"""
import hashlib, re, struct, sys

CAMPO_APP = 0x0C02, 0x0C05  # na particao 1: tamanho do aplicativo e espaco reservado para ele


def blocos(d):
    o = 0
    while o < len(d):
        n, = struct.unpack_from('>I', d, o + 8)
        yield d[o:o + 8], d[o + 12:o + 12 + n]
        o += 12 + n
    assert o == len(d), 'arquivo original incompleto'


def tabela(b, tamanho):  # pares (campo, valor) depois de "Imag"
    b, i, reserva, achou = bytearray(b), 4, None, False
    while b[i:i + 4] != b'END\0':
        campo, valor = struct.unpack_from('<II', b, i)
        if campo == CAMPO_APP[0]:
            struct.pack_into('<I', b, i + 4, tamanho)
            achou = True
        reserva = valor if campo == CAMPO_APP[1] else reserva
        i += 8
    assert achou and reserva, 'tabela da imagem em formato desconhecido'
    return bytes(b), reserva


def corrige_longa(app, a, alvo, longe):  # troca o alvo de uma chamada de 4 bytes; ver 9_fonte.py
    p, x = struct.unpack_from('<HH', app, a)
    desl = (((p & 0xFFF) ^ 0x800) - 0x800) * 512 + ((x >> 8 & 15) << 4 | x >> 1 & 15) * 2
    assert p >> 12 == 15 and x & 0xF0E1 == 0xE021 and a + desl == alvo + longe, f'chamada inesperada em {a:#x}'
    desl = alvo - a
    struct.pack_into('<HH', app, a, 0xF000 | desl >> 9 & 0xFFF, 0xE021 | (desl >> 5 & 15) << 8 | (desl >> 1 & 15) << 1)


original, app, rotulos, simbolos, longas, saida = sys.argv[1:7]
orig, novo = open(original, 'rb').read(), bytearray(open(app, 'rb').read())
onde = {}
for l in open(simbolos, errors='replace'):
    m = re.match(r'([0-9a-f]{8}) .*\s(\S+)\s*$', l)
    if m:
        a = int(m[1], 16)
        onde[m[2]] = a & 0x7FFFFFFF if a >> 31 else a
for l in open(longas):
    chamada, alvo, longe = l.split()
    corrige_longa(novo, onde[chamada], onde[alvo], int(longe, 0))
partes, velho = [], None
for tipo, b in blocos(orig):
    if tipo == b'PARTDATA':
        n, = struct.unpack_from('>I', b)
        if n == 1:
            t, reserva = tabela(b[4:], len(novo))
            b = b[:4] + t
        if n == 9:
            velho, b = b[4:], b[:4] + novo
    partes.append(tipo + struct.pack('>I', len(b)) + b)
fim = b''.join(partes)
if len(novo) > reserva:
    sys.exit(f'ERRO: o aplicativo tem {len(novo)} bytes e so ha {reserva} reservados')
mudou = [(n, int(a, 16), onde[n]) for a, n in (l.split() for l in open(rotulos)) if n in onde and onde[n] != int(a, 16)]
codigo = [x for x in mudou if x[1] < 0x78000000]
torto = [x for x in mudou if x[1] >= 0x78000000 and (x[1] ^ x[2]) & 3]
open(saida, 'wb').write(fim)
print('aplicativo:', 'IDENTICO ao original' if novo == velho else f'diferente do original ({len(velho)} -> {len(novo)} bytes)')
print('arquivo:   ', 'IDENTICO ao original' if fim == orig else 'diferente do original', hashlib.sha256(fim).hexdigest())
if codigo:
    print(f'ERRO: {len(codigo)} pontos do codigo mudaram de endereco, a partir de {codigo[0][0]}. Tabelas de funcoes guardam enderecos '
          'fixos: mantenha o tamanho de cada funcao.')
if torto:
    print(f'ERRO: {len(torto)} tabelas ou textos perderam o alinhamento de 4 bytes, a partir de {torto[0][0]}.')
if fim != orig:
    print('AVISO: a verificacao (particao 0) e a assinatura final sao as do original e nao valem para este arquivo. Nao grave no aparelho.')
sys.exit(1 if codigo or torto else 0)
