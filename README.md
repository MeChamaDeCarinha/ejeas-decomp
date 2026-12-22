# EJEAS V6 PRO+ decomp

Engenharia reversa do firmware do intercomunicador EJEAS V6 PRO+ (Qualcomm QCC512x, núcleo Kalimba). O objetivo é entender e documentar o aplicativo, função por função.

Projeto não oficial, sem vínculo com a EJEAS ou a Qualcomm. Ele **não** contém o firmware nem gera um arquivo para gravar no aparelho.

## Estado
Todas as funções das duas versões viram C que **compila com o gcc e roda no PC**.

| | 1.4.0 | 1.7.0 |
|---|---|---|
| Funções | 7.798 | 8.150 |
| Funções com nome vindo dos logs | 267 | 248 |
| Instruções | 192.617 | 203.678 |
| Instruções sem tradução (só na partida do chip) | 29 | 28 |
| Instruções com valor deduzido (`INCERTO`) | 8 | 9 |

### O que isto não é
- Não é o código-fonte original: nomes de variáveis, tipos e comentários se perderam.
- Não gera firmware para o aparelho. Para isso falta o compilador Kalimba da Qualcomm, que é fechado, e o arquivo da EJEAS parece ser assinado.
- O programa no PC não simula o rádio, o áudio nem os botões. Ele permite chamar as funções uma a uma. As que esperam uma resposta do chip podem não terminar.
- Cobre o aplicativo (partição 9). A partição 5, provavelmente o sistema da Qualcomm, ficou de fora.

### Como o resultado foi conferido
Prova com resultado conhecido: rotinas do próprio firmware, compiladas para o PC, contra o Python. Tudo igual nas duas versões.

| Rotina do firmware | Casos por versão |
|---|---|
| SHA-256 | 5 |
| `sprintf` (`%d %x %s %f %e %g`…) | 211 |
| Contas e conversões de `double` | 1.064 |
| Divisões de 32 e 64 bits | 900 |
| Multiplicação modular de 2048 bits (RSA) | 4 |
| Ponto fixo de 72 bits | 7 |
| Cópia de memória | 28 |

| Outro teste | Resultado |
|---|---|
| Cada função inteira, compilada, contra um emulador das instruções originais, com entradas aleatórias | 0 diferenças em 15.926 funções; 22 não puderam ser testadas |
| Instruções percorridas nesse teste | 80% |
| Desvios refeitos a partir do C contra os saltos originais | 0 divergências |

A comparação com o emulador não acha um erro de interpretação que os dois lados tenham em comum. Quem acha é a prova com resultado conhecido, e ela exercita formas de instrução que somam cerca de 91% do código. O resto é quase todo variação de tamanho dos mesmos acessos à memória, mas ainda pode esconder erros.

## Como usar
Precisa de Linux de 64 bits, Python 3, `gcc`, `curl` e `unzip`. Não há bibliotecas para instalar.
```bash
./scripts/0_baixar.sh   # baixa os firmwares do link oficial e confere os hashes
./scripts/rodar.sh      # gera o C, compila e roda todos os testes (alguns minutos)
```
Para só recompilar depois de editar `decomp/*.c`:
```bash
./scripts/compilar.sh 1.7.0
```
O programa chama qualquer função pelo endereço, com até quatro argumentos. Exemplo com o resto da divisão de 1000 por 7:
```bash
$ build/v6pro_plus_1.7.0 particoes/p9_170.bin 0x7de22 1000 7
r0 = 0x00000006  r1 = 0x00000000
```
Para usar as funções em outro programa, há a biblioteca `build/v6pro_plus_1.7.0.so`. O `scripts/8_provar.py` mostra como.

Um trecho de `decomp/v6pro_plus_1.7.0.c`:
```c
/* 002a66, 70 bytes; chamada por func_002f1c */
u32 Suspend_phone_music__002a66(void) {
    u32 r0 = 0;
    LOG(TXT(0x7807f67a, "Suspend phone music\n"));
    r0 = func_004456(0);
    if (r0 != 0) {
        if (((U16(0x1071a) >> 1) & 1) == 0) {
            func_00b4bc();
            W16(0x1071a) = (U16(0x1071a) & -3) | 2;
        }
    }
    r0 = func_00b398(4);
    return r0;
}
```

### Como ler
| Texto | Significado |
|---|---|
| `r0`…`r9`, `rMAC` | registradores; `r0` a `r3` são os parâmetros e `r0` é o retorno |
| `ret_r1` | segunda metade de um retorno de 64 bits |
| `U8(x)`, `S16(x)`, `U32(x)` | leitura no endereço `x` do aparelho |
| `W8(x) = v`, `W16(x) = v`, `U32(x) = v` | escrita |
| `g_10664` | variável global de 32 bits no endereço 0x10664 |
| `local_20`, `pilha_4` | variável local; parâmetro recebido pela pilha |
| `TXT(endereço, "texto")` | endereço de um texto na flash; mudar o texto aqui não muda nada |
| `COM_PILHA(f(a), x, y)` | chamada com argumentos também na pilha |
| `CHAMA(p, …)` | chamada por ponteiro; pode listar argumentos a mais |
| `repete (n) {` | laço de hardware |
| `(s32)a < (s32)b` | comparação com sinal; sem `(s32)`, é sem sinal |
| `SAR`, `LSL`, `ASL` | deslocamentos com sinal ou com quantidade variável |
| `MAC`, `MACB`, `acc_…` | acumuladores de 72 bits |
| `cmp_a`, `arg1`, `indice` | valor guardado antes de mudar |
| `NAO_TRADUZIDA(...)`, `INCERTO(x)` | instrução sem tradução (para o programa); valor deduzido |

## Estrutura
| Caminho | Conteúdo |
|---|---|
| `docs/formato.md` | formato do arquivo e das instruções |
| `docs/funcoes.md` | funções identificadas |
| `scripts/kalimba.py` | decodificador das instruções |
| `scripts/programa.py` | separa funções, textos e nomes |
| `scripts/6_decompilar.py`, `scripts/em_c.py` | geram o C |
| `scripts/pc/` | memória, pilha e aritmética do chip, para compilar no PC |
| `scripts/compilar.sh` | compila |
| `scripts/5_conferir.py`, `7_verificar.py`, `8_provar.py` | testes |
| `scripts/pesquisa/` | experimentos que deduziram o formato (argumento: `particoes`) |
| `firmware/`, `particoes/`, `extraidos/`, `mapas/`, `decomp/`, `build/` | gerados localmente, fora do git |

## Ideias para continuar
- [ ] Dar nomes às funções e variáveis globais mais usadas
- [ ] Parear as funções iguais entre a 1.4.0 e a 1.7.0

## Cuidados
- O firmware pertence à EJEAS e à Qualcomm. Não envie para o repositório os binários, os mapas, o `decomp/` nem o `build/`, que contêm o código completo.
- O arquivo parece ser assinado: o aparelho pode recusar um firmware alterado.
