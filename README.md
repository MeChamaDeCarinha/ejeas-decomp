# EJEAS V6 PRO+ decomp

Engenharia reversa do firmware do intercomunicador EJEAS V6 PRO+ (Qualcomm QCC512x, núcleo Kalimba). O objetivo é entender e documentar o aplicativo, função por função.

Projeto não oficial, sem vínculo com a EJEAS ou a Qualcomm. Ele **não** contém o firmware nem nada da Qualcomm, e nada aqui foi gravado num aparelho.

## Estado

Há dois resultados, para as duas versões:

- **Fonte em assembly que recompila o firmware idêntico**: com as ferramentas da própria Qualcomm, o arquivo final sai igual ao da EJEAS, byte a byte (mesmo SHA-256).
- **C que compila com o gcc e roda no PC**, para ler e testar as funções. Este C não é compilado para o aparelho.

|                                                                  | 1.4.0    | 1.7.0    |
| ---------------------------------------------------------------- | -------- | -------- |
| Firmware recompilado                                             | idêntico | idêntico |
| Funções                                                          | 7.800    | 8.152    |
| Funções com nome vindo dos logs                                  | 272      | 251      |
| Instruções no C                                                  | 192.611  | 203.673  |
| Instruções sem tradução para C (só na partida e em interrupções) | 28       | 28       |

### O que isto não é

- Não é o código-fonte original: nomes de variáveis, tipos e comentários se perderam. O fonte que recompila é assembly.
- Não gera um firmware **modificado** pronto para gravar. O arquivo é assinado com RSA-2048 (PSS), conferido pelo aparelho na atualização; a verificação (partição 0) e a assinatura no fim do arquivo são copiadas do original e só valem para ele. O aparelho recusa um arquivo alterado. Ver [`docs/formato.md`](docs/formato.md#atualização-e-validação).
- Só o aplicativo (partição 9) e o seu tamanho na partição 1 são refeitos. As outras partições são copiadas do original.
- O programa no PC não simula o rádio, o áudio nem os botões. Ele permite chamar as funções uma a uma. As que esperam uma resposta do chip podem não terminar.
- Cobre o aplicativo (partição 9). A partição 5, provavelmente o sistema da Qualcomm, ficou de fora.

### Como o resultado foi conferido

O decodificador foi comparado com o desmontador oficial (`kobjdump`), instrução por instrução: 396.232 iguais, 0 diferentes e 52 sem tradução nossa, somando as duas versões. Essa comparação achou erros na primeira versão do decodificador, já corrigidos:

- um salto "maior ou igual" era lido sem sinal (mais de 500 lugares por versão);
- três constantes de máscara e um acesso de 16 bits estavam errados;
- alguns saltos longos e retornos com condição não eram traduzidos.

Prova com resultado conhecido: rotinas do próprio firmware, compiladas para o PC, contra o Python. Tudo igual nas duas versões.

| Rotina do firmware                       | Casos por versão |
| ---------------------------------------- | ---------------- |
| SHA-256                                  | 5                |
| `sprintf` (`%d %x %s %f %e %g`…)         | 211              |
| Contas e conversões de `double`          | 1.064            |
| Divisões de 32 e 64 bits                 | 900              |
| Multiplicação modular de 2048 bits (RSA) | 4                |
| Ponto fixo de 72 bits                    | 7                |
| Cópia de memória                         | 28               |

| Outro teste                                                                                          | Resultado                                                   |
| ---------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| Cada função inteira, compilada, contra um emulador das instruções originais, com entradas aleatórias | 0 diferenças em 15.937 funções; 15 não puderam ser testadas |
| Instruções percorridas nesse teste                                                                   | 80%                                                         |
| Desvios refeitos a partir do C contra os saltos originais                                            | 0 divergências                                              |

O emulador e o C usam o mesmo decodificador, então um erro de leitura não aparece nesse teste. Quem o acha é a comparação com o desmontador oficial, que confere o texto das instruções. Os efeitos indiretos, como quais instruções mudam as condições de salto, dependem da prova com resultado conhecido.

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

### Recompilar o firmware

Precisa também de Docker e do **ADK QCC512x 6.4 da Qualcomm** (pasta `tools/kcc`), que tem licença própria e não vem aqui. As ferramentas são de Windows e rodam com Wine num contêiner sem rede.

```bash
export KCC=/caminho/do/adk/tools/kcc
./scripts/firmware.sh 1.7.0     # cerca de 1 minuto; grava build/V6PRO+_1.7.0.bin e compara com o original
```

Na primeira vez, o script cria `fonte/1.7.0/` (`partida.asm`, `app.asm` e `dados.asm`). Depois, ele compila o que estiver lá, com as suas mudanças; `--refazer-fonte` descarta as mudanças e gera tudo de novo.

**Ao editar, mantenha o tamanho de cada função.** Ponteiros de função guardados como números não acompanham o código, e o script acusa erro se algum ponto mudar de endereço.

Para comparar o decodificador com o desmontador oficial:

```bash
python3 scripts/11_comparar_oficial.py particoes 1.7.0 fonte/1.7.0/obj/app.lst
```

### Como ler

| Texto                                   | Significado                                                     |
| --------------------------------------- | --------------------------------------------------------------- |
| `r0`…`r9`, `rMAC`                       | registradores; `r0` a `r3` são os parâmetros e `r0` é o retorno |
| `ret_r1`                                | segunda metade de um retorno de 64 bits                         |
| `U8(x)`, `S16(x)`, `U32(x)`             | leitura no endereço `x` do aparelho                             |
| `W8(x) = v`, `W16(x) = v`, `U32(x) = v` | escrita                                                         |
| `g_10664`                               | variável global de 32 bits no endereço 0x10664                  |
| `local_20`, `pilha_4`                   | variável local; parâmetro recebido pela pilha                   |
| `TXT(endereço, "texto")`                | endereço de um texto na flash; mudar o texto aqui não muda nada |
| `COM_PILHA(f(a), x, y)`                 | chamada com argumentos também na pilha                          |
| `CHAMA(p, …)`                           | chamada por ponteiro; pode listar argumentos a mais             |
| `repete (n) {`                          | laço de hardware                                                |
| `(s32)a < (s32)b`                       | comparação com sinal; sem `(s32)`, é sem sinal                  |
| `SAR`, `LSL`, `ASL`                     | deslocamentos com sinal ou com quantidade variável              |
| `MAC`, `MACB`, `acc_…`                  | acumuladores de 72 bits                                         |
| `cmp_a`, `arg1`, `indice`               | valor guardado antes de mudar                                   |
| `NAO_TRADUZIDA(...)`                    | instrução sem tradução (para o programa)                        |

## Estrutura

| Caminho                                                                            | Conteúdo                                                                    |
| ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| `docs/formato.md`                                                                  | formato do arquivo, das instruções e da validação (assinatura, secure boot) |
| `docs/funcoes.md`                                                                  | funções identificadas                                                       |
| `scripts/kalimba.py`                                                               | decodificador das instruções                                                |
| `scripts/programa.py`                                                              | separa funções, textos e nomes                                              |
| `scripts/6_decompilar.py`, `scripts/em_c.py`                                       | geram o C                                                                   |
| `scripts/pc/`                                                                      | memória, pilha e aritmética do chip, para compilar no PC                    |
| `scripts/compilar.sh`                                                              | compila o C para o PC                                                       |
| `scripts/firmware.sh`, `9_fonte.py`, `10_empacotar.py`, `scripts/kcc/`             | geram o fonte em assembly, recompilam o firmware e comparam                 |
| `scripts/5_conferir.py`, `7_verificar.py`, `8_provar.py`, `11_comparar_oficial.py` | testes                                                                      |
| `scripts/pesquisa/`                                                                | experimentos que deduziram o formato (argumento: `particoes`)               |
| `firmware/`, `particoes/`, `extraidos/`, `mapas/`, `decomp/`, `fonte/`, `build/`   | gerados localmente, fora do git                                             |

## Ideias para continuar

- [ ] Dar nomes às funções e variáveis globais mais usadas
- [ ] Parear as funções iguais entre a 1.4.0 e a 1.7.0

## Cuidados

- O firmware pertence à EJEAS e à Qualcomm. Não envie para o repositório os binários, os mapas, o `decomp/`, o `fonte/` nem o `build/`, que contêm o código completo, nem arquivos do ADK.
- O arquivo é assinado (RSA-2048 PSS) e conferido na atualização: o aparelho recusa um firmware alterado. Há indícios de secure boot; ver [`docs/formato.md`](docs/formato.md#atualização-e-validação).
