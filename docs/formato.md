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

## Instruções Kalimba decifradas
| Código | Significado | Confiança |
|---|---|---|
| `Fppp Ehxl`, `x`=2/3, `l` ímpar | chamada; destino = pc + `ppp`(com sinal)·512 + `h`·32 + (`xl` & 0x1E) | alta |
| `4CD8` | retorno | alta |
| `1Cxx`/`1Dxx`, `48xx`/`49xx` | salva / restaura registradores | alta |
| `F780 Fppp Eh5l` | constante 0x78000000 + (`ppp`<<8 \| `h`<<4 \| `l`) | alta: 86% caem no início de um texto |
| `F780 Fkkr iiii` | registrador `r`-2 = 0x78000000 + (`kk`<<13 \| ((`i`>>11)&7)<<10 \| `i`&0x3FF) | alta (nº do registrador: provável) |
| `6cdd` | salto; destino = pc + `dd`(com sinal)·2 | alta: 98% caem no início de uma instrução |
| `60`, `62`, `6E`/`6F` | se igual, se diferente, sempre | provável |
| `Fxxx` | prefixo que completa a constante da instrução seguinte | alta |
| `0410` | compara r0 com 0 | hipótese |

`0x78000000` corresponde ao início do conteúdo da partição 9.
