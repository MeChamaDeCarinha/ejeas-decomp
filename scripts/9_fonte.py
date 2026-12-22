"""Transforma a particao 9 em codigo-fonte que as ferramentas Kalimba da Qualcomm montam de volta, byte a byte.

  9_fonte.py elf   particoes versao saida   embrulha a particao em dois .elf, para o kobjdump ler
  9_fonte.py fonte particoes versao saida   le as listagens do kobjdump e escreve partida, app e dados (.asm)
"""
import bisect, collections, os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kalimba import FLASH
from programa import Programa

C = {'partida': 0x68, 'app': 0x8C, 'minim': 0x80000006, 'maxim': 6, 'maquina': 219, 'longe': 0x20000, 'flags': 0x220}
NUM = r'(?<![\w#])(?:0x[0-9a-f]+|\d+)\b'


def elf(dados, modo):
    nomes = b'\0.text\0.shstrtab\0'
    fim = 52 + (len(dados) + 3 & ~3)
    cab = struct.pack('<16sHHIIIIIHHHHHH', b'\x7fELF\1\1\1', 2, C['maquina'], 1, 0, 0, fim + 20, C['flags'], 52, 0, 0, 40, 3, 2)
    sec = [(0,) * 10, (1, 1, modo, 0, 52, len(dados), 0, 0, 4, 0), (7, 3, 0, 0, fim, len(nomes), 0, 0, 1, 0)]
    return (cab + dados).ljust(fim, b'\0') + nomes.ljust(20, b'\0') + b''.join(struct.pack('<10I', *s) for s in sec)


def listagem(caminho, ini, fim):
    r = []
    for l in open(caminho, errors='replace'):
        m = re.match(r'\s*([0-9a-f]+):\t([0-9a-f ]+?)\s*\t(.*)', l)
        if m and ini <= int(m[1], 16) < fim:
            r.append((int(m[1], 16), len(m[2].split()), m[3].strip()))
    pos = ini
    for a, n, _ in r:
        assert a == pos, f'listagem com buraco em {pos:#x}'
        pos += n
    assert pos == fim, f'listagem termina em {pos:#x}, esperado {fim:#x}'
    return r


def fim_do_codigo(caminho, limite):  # o que vem depois do ultimo retorno sao tabelas
    return max(int(m[1], 16) for m in re.finditer(r'^\s*([0-9a-f]+):\t[^\t]*\trts;', open(caminho, errors='replace').read(), re.M)
               if int(m[1], 16) < limite) + 2


def texto(b):
    return '.ascii "' + ''.join(chr(x) if 32 <= x < 127 and x not in b'"\\' else f'\\{x:03o}' for x in b) + '"'


def fonte(p, pasta):
    d, lst = p.dados, os.path.join(pasta, 'obj')
    fim = fim_do_codigo(f'{lst}/app.lst', p.fim_codigo)
    partida, app = listagem(f'{lst}/partida.lst', 0, C['partida']), listagem(f'{lst}/app.lst', C['app'], fim)
    rot, publico = {}, set()  # endereco -> rotulo de codigo; publicos sao usados pelo outro arquivo
    for o, _, t in partida + app:
        m = re.search(r'\b(?:jump|call|do) (?:\(m\) )?0x([0-9a-f]+);', t)
        if m:
            a = int(m[1], 16)
            rot[a] = f'L_{a:06x}'
            if (o < C['partida']) != (a < C['partida']):
                publico.add(a)
    ini = {a for a, _, _ in partida + app}
    fora = sorted(a for a in rot if a not in ini)
    assert not fora, f'saltos para o meio de instrucao: {[hex(a) for a in fora]}'
    for a, f in p.funcoes.items():
        if a in ini:
            rot[a] = re.sub(r'[^A-Za-z0-9_]', '_', f.nome) if f.nome else f'func_{a:06x}'
            rot[a] += '' if rot[a].endswith(f'{a:06x}') else f'__{a:06x}'
    dentro = lambda v: FLASH + fim <= v < FLASH + len(d)
    ref = {}  # endereco na flash -> rotulo de dados
    marca = lambda v: ref.setdefault(v, f'D_{v - FLASH:06x}')

    def simbolos(t):
        m = re.search(r'\b(jump|call|do) (?:\(m\) )?0x([0-9a-f]+);', t)
        if m:
            return t[:m.start()] + f'{m[1]} {rot[int(m[2], 16)]};'
        return re.sub(NUM, lambda m: marca(int(m[0], 0)) if dentro(int(m[0], 0)) else m[0], t)

    longas = []

    def codigo(ins, sai):
        for a, n, t in ins:
            if a in rot:
                f = p.funcoes.get(a)
                sai.append(('\n' if f else '') + (f'.global {rot[a]}\n' if f or a in publico else '') + f'{rot[a]}:')
            s = re.sub(r'kalcode\((?=[0-9a-f]+\))', 'kalcode(0x', simbolos(t))
            m = re.match(r'call \(m\) 0x([0-9a-f]+);', t)
            if m and n == 4 and -512 <= int(m[1], 16) - a <= 508:
                # cabia na chamada curta, mas o original usou a longa. O ligador sempre encurta, entao aqui o alvo
                # fica longe de proposito (LONGE) e o 10_empacotar.py poe o alvo certo depois
                k = int(m[1], 16)
                sai.insert(0, f'.set LONGE_{k:06x}, {k + C["longe"] | 1:#x}')
                sai.append(f'.global LONGA_{a:06x}\nLONGA_{a:06x}:')
                s = f'call LONGE_{k:06x};  // {rot[k]}'
                longas.append(f'LONGA_{a:06x} {rot[k]} {C["longe"]:#x}\n')
            m = re.search(r'D_([0-9a-f]{6})', s)
            tx = p.textos.get(int(m[1], 16)) if m else None
            if tx:
                s += '  // ' + ascii(tx)[1:-1].replace('\\n', ' ').rstrip('\\')[:90]
            sai.append('\t' + s)

    a1 = ['.section pm_app, "ax"']
    codigo(app, a1)
    a2 = ['.section pm_partida, "ax"']
    codigo(partida, a2)
    a2.append('// cabecalho lido pela partida; o primeiro valor muda a cada versao')
    for o in range(C['partida'], C['app'], 4):
        v, = struct.unpack_from('<I', d, o)
        a2.append(f'\t.long {marca(v) if dentro(v) else hex(v)}')
    # dados: palavras alinhadas que apontam para dentro dos proprios dados viram simbolos
    base = fim + 3 & ~3
    ptr = {}
    for o in range(base, len(d) - 3, 4):
        v, = struct.unpack_from('<I', d, o)
        if dentro(v):
            ptr[o] = marca(v)
    alvo = {v - FLASH: n for v, n in ref.items()}
    cortes = sorted({fim, len(d)} | set(alvo) | set(ptr) | {o + 4 for o in ptr})
    a3 = ['.section dmconst, "a"']
    i = 0
    while cortes[i] < len(d):
        o, q = cortes[i], cortes[i + 1]
        i += 1
        if o in alvo:
            a3.append(f'.global {alvo[o]}\n{alvo[o]}:')
        if o in ptr:
            assert q - o == 4, f'ponteiro cortado em {o:#x}'
            a3.append(f'\t.long {ptr[o]}')
            continue
        while o < q:  # textos legiveis como texto, o resto como numeros
            m = re.compile(rb'[\x20-\x7e\n\r\t]{4,}\0').match(d, o, q)
            if m:
                a3.append('\t' + texto(m[0]))
                o = m.end()
                continue
            m = re.compile(rb'[\x20-\x7e\n\r\t]{4,}\0').search(d, o, q)
            z = min(m.start() if m else q, o + 16)
            a3.append('\t.byte ' + ','.join(f'0x{x:02x}' for x in d[o:z]))
            o = z
    for nome, linhas in (('partida', a2), ('app', a1), ('dados', a3)):
        open(f'{pasta}/{nome}.asm', 'w').write('\n'.join(linhas) + '\n')
    open(f'{lst}/rotulos.txt', 'w').write(''.join(f'{a:08x} {n}\n' for a, n in sorted([*rot.items(), *ref.items()])))
    open(f'{lst}/longas.txt', 'w').write(''.join(longas))
    print(f'{p.versao}: {len(partida) + len(app)} instrucoes, {len(rot)} rotulos de codigo, {len(ref)} de dados, {len(ptr)} ponteiros')


if __name__ == '__main__':
    modo, particoes, versao, saida = sys.argv[1:5]
    p = Programa(particoes, versao)
    if modo == 'elf':
        for nome, m in (('partida', C['maxim']), ('app', C['minim'])):
            open(f'{saida}/obj/{nome}_orig.elf', 'wb').write(elf(p.dados[:p.fim_codigo], m))
    else:
        fonte(p, saida)
