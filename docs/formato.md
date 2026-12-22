# Formato do firmware

Deduzido dos próprios arquivos, sem documentação oficial. Valores de 16 bits em little-endian; endereços em bytes.

## Arquivo DFU
Sequência de blocos: 8 letras de identificação, tamanho (32 bits, big-endian) e conteúdo.

| Bloco | Conteúdo |
|---|---|
| `APPUHDR5` | cabeçalho, identifica `QCC512Xx` |
| `PARTDATA` | partição: número (32 bits, big-endian) e dados |
| `APPUPFTR` | 256 bytes finais, provavelmente uma assinatura digital |

| Partição | Conteúdo | 1.4.0 x 1.7.0 |
|---|---|---|
| 0 | 16 bytes, provavelmente verificação | muda |
| 1 | tabela da imagem | muda |
| 4, 6 | dados e configuração | iguais |
| 5 | código, provavelmente do sistema (outro núcleo) | igual |
| 7 | arquivos: avisos sonoros, configuração, módulos de áudio | muda |
| 9 | **aplicativo**, alvo principal | muda |

## Instruções Kalimba
A referência completa é `scripts/kalimba.py`. Resumo do que foi deduzido:

Cada instrução tem 16 bits. Palavras `Fxxx` são prefixos que ampliam a constante ou os registradores da instrução seguinte (até 3).

**Registradores.** Com 3 bits: 0 = zero, 1 = `rMAC`, 2 a 7 = `r0` a `r5`. Com 4 bits, mais 8 a 12 = `r6` a `r10`, 13 = `rLink`, 14 = `FP`.

| Código | Significado |
|---|---|
| `0xxx` | soma, cópia, subtração, comparação e extensão de sinal; `0000` = nada |
| `1xxx` | `& \| ^ << >> *`; com origem 0, endereço de variável local |
| `1C`–`1F`, `48`–`4B` | salva / restaura registradores; `1C00`–`1C3F` empilha argumentos |
| `2xxx`, `3xxx` | soma / subtração com constante; destino 0 = comparação |
| `40`–`47` | multiplicação por constante |
| `4Cxx` | ajuste de pilha, laço de hardware, divisão, chamada por registrador, `4CD8` = retorno |
| `4E`, `4F` | chamada curta |
| `5xxx` | deslocamento por 1–8, 12, 14, 16, 20, 22, 24, 31 ou 32; com origem 0, endereço de local distante |
| `6xxx` | salto: `== != <u >=u < > <=` e sempre |
| `7xxx` | constante e soma nos registradores altos |
| `8`–`B` | leitura e escrita com deslocamento |
| `Cxxx` | `&` e `\|` com máscara de uma tabela |
| `Dxxx` | leitura e escrita de variável local |
| `Exxx` | leitura e escrita com registrador de índice |
| `Fxxx Exxx` | chamada longa (condicional com dois prefixos), salto longo, laço longo, empilhar constante ou lista |
| `Fxxx Cxxx/Dxxx` | contas com três registradores, condição ou memória; operações de pilha |

- `0x78000000` corresponde ao início do conteúdo da partição 9.
- Tabelas de `switch` guardam o endereço da instrução + 1. O bit 0 indica o modo de 16 bits.
- Leituras, cópias e contas atualizam as condições de salto; constantes não.
- O endereço `0x00000c` tem um `memcpy(destino, origem, tamanho)` em modo de 32 bits, que não foi decodificado.

### Sem significado confirmado
- Montagem e leitura das partes do acumulador de 72 bits (ponto flutuante).
- Algumas instruções de inicialização, antes de `0x000400`.
- Máscaras 24 e 27 da tabela de `&` (valores 0x1FFF e 0x4000 deduzidos pelo padrão) e as formas `CD1`, `CD5` e `CF5`.
