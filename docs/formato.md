# Formato do firmware

Deduzido dos próprios arquivos e conferido com as ferramentas Kalimba da Qualcomm (ADK QCC512x 6.4). Valores de 16 bits em little-endian; endereços em bytes.

## Arquivo DFU

Sequência de blocos: 8 letras de identificação, tamanho (32 bits, big-endian) e conteúdo.

| Bloco      | Conteúdo                                               |
| ---------- | ------------------------------------------------------ |
| `APPUHDR5` | cabeçalho, identifica `QCC512Xx`                       |
| `PARTDATA` | partição: número (32 bits, big-endian) e dados         |
| `APPUPFTR` | 256 bytes finais, provavelmente uma assinatura digital |

| Partição | Conteúdo                                                 | 1.4.0 x 1.7.0 |
| -------- | -------------------------------------------------------- | ------------- |
| 0        | 16 bytes, provavelmente verificação                      | muda          |
| 1        | tabela da imagem                                         | muda          |
| 4, 6     | dados e configuração                                     | iguais        |
| 5        | código, provavelmente do sistema (outro núcleo)          | igual         |
| 7        | arquivos: avisos sonoros, configuração, módulos de áudio | muda          |
| 9        | **aplicativo**, alvo principal                           | muda          |

**Partição 1.** `Imag`, depois pares (campo, valor) de 32 bits até `END`. O campo `0x0C02` é o tamanho da partição 9, e o `0x0C05`, o espaço reservado para ela (`0x90000` na 1.4.0, `0xa0000` na 1.7.0).

## Partição 9

| Trecho                                        | Conteúdo                                                                               |
| --------------------------------------------- | -------------------------------------------------------------------------------------- |
| `0x00`–`0x68`                                 | partida e `memcpy(destino, origem, tamanho)` (em `0x0c`), em modo de 32 bits (_Maxim_) |
| `0x68`–`0x8c`                                 | cabeçalho: um número por versão, marcas e ponteiros                                    |
| `0x8c`–`0x780f0` (1.4.0) ou `0x7edb4` (1.7.0) | código em modo de 16 bits (_Minim_)                                                    |
| até o fim                                     | tabelas e textos                                                                       |

No assembly oficial, `kas -minim` gera instruções de 32 bits marcadas como Minim, e `klink --relax` as encurta para 16. Na 1.4.0, uma única chamada (`0x64a5c`) ficou na forma longa embora coubesse na curta. O ligador sempre a encurta, então o `10_empacotar.py` acerta o destino dela depois.

## Instruções Kalimba

A referência completa é `scripts/kalimba.py`. Resumo do que foi deduzido:

Cada instrução tem 16 bits. Palavras `Fxxx` são prefixos que ampliam a constante ou os registradores da instrução seguinte (até 3).

**Registradores.** Com 3 bits: 0 = zero, 1 = `rMAC`, 2 a 7 = `r0` a `r5`. Com 4 bits, mais 8 a 12 = `r6` a `r10`, 13 = `rLink`, 14 = `FP` e 15 = `rMACB`. Nas contas `Cxxx`/`Dxxx` com prefixo, 14 é o registrador de estado (`rFlags`).

| Código               | Significado                                                                                         |
| -------------------- | --------------------------------------------------------------------------------------------------- |
| `0xxx`               | soma, cópia, subtração, comparação e extensão de sinal; `0000` = nada                               |
| `1xxx`               | `& \| ^`, deslocamento lógico, aritmético e `*`; com origem 0, endereço de variável local           |
| `1C`–`1F`, `48`–`4B` | salva / restaura registradores; `1C00`–`1C3F` empilha argumentos                                    |
| `2xxx`, `3xxx`       | soma / subtração com constante; destino 0 = comparação                                              |
| `40`–`47`            | multiplicação por constante                                                                         |
| `4Cxx`               | ajuste de pilha, laço de hardware, divisão, chamada por registrador, `4CD8` = retorno               |
| `4E`, `4F`           | chamada curta                                                                                       |
| `5xxx`               | deslocamento por 1–8, 12, 14, 16, 20, 22, 24, 31 ou 32; com origem 0, endereço de local distante    |
| `6xxx`               | salto: `== != <u >= < > <=` e sempre; só o `<u` é sem sinal                                         |
| `7xxx`               | constante e soma nos registradores altos                                                            |
| `8`–`B`              | leitura e escrita com deslocamento                                                                  |
| `Cxxx`               | `&` e `\|` com máscara de uma tabela                                                                |
| `Dxxx`               | leitura e escrita de variável local                                                                 |
| `Exxx`               | leitura e escrita com registrador de índice                                                         |
| `Fxxx Exxx`          | chamada longa (condicional com dois prefixos), salto longo, laço longo, empilhar constante ou lista |
| `Fxxx Cxxx/Dxxx`     | contas com três registradores, condição ou memória; operações de pilha                              |

- `0x78000000` corresponde ao início do conteúdo da partição 9.
- Tabelas de `switch` guardam o endereço da instrução + 1. O bit 0 indica o modo de 16 bits.
- Leituras, **escritas**, cópias e contas atualizam as condições de salto; constantes não. Depois de uma escrita, a condição é a do valor escrito.
- Deslocamento por registrador: quantidade positiva vai para a esquerda, negativa para a direita.
- Constante com um prefixo tem 20 bits com sinal. Valores positivos que usariam o bit 19 ganham um prefixo `F000` a mais.
- Deslocamento curto da pilha (`Dxxx`, 6 bits): 0 a 55 são variáveis locais; 56 a 63 valem −8 a −1 e são argumentos recebidos.
- `Fxxx ExxN` sem deslocamento: `N` é o registrador de índice.
- `Fxxx CE4x`: conta curta com condição. O campo do meio é uma tabela: 2 = +1, 3 = −1, 10 = +2, 14 = extensão de sinal de 8 bits, 15 = de 16 bits.
- Constantes da tabela de `&` e `\|` fora do padrão: índice 24 = `0x7FFF`, 25 = `0x8000`, 26 = `0xFFFF`, 27 = `0x10000`, 28 = `0xFFFFF`, 29 = `0x7FF00000`, 30 = `0x7FFFFFFF`, 31 = `0x80000000`.
- `C09`/`C29` (conta com um endereço fixo de memória) leva o sinal do endereço, para os registradores do chip em `0xFFFF8xxx`; `D09`/`D29` não.
- `CF5` com dois prefixos: acesso de 16 bits em endereço ímpar.
- `CDCx` com um prefixo: retorno com condição.

### Acumuladores de 72 bits

`rMAC` e `rMACB` têm três partes: alta (8 bits), média (32) e baixa (32). Um registrador comum entra e sai pela parte média.

- `F00x FR00 C8DE` (`rMAC`) ou `C8DF` (`rMACB`): `x` = 4, 5 ou 6 troca a parte média (levando o sinal para a alta), só a baixa ou só a alta; 1 carrega o acumulador inteiro pela parte baixa.
- As multiplicações para o acumulador são fracionárias: o produto entra deslocado 1 bit.
- `Div = rMAC / x` usa um dividendo de 64 bits.

### Sem significado confirmado

- `kalcode(8d008000)` e `kalcode(8d028000)`, na partida: nem o desmontador oficial dá um nome a elas.
- Se `rMAC = r1 LSHIFT 0 (LO)`, na divisão de 64 por 32 bits (`0x396`), leva o sinal para a parte alta. O C supõe que não.
