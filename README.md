# EJEAS V6 PRO+ decomp

Engenharia reversa do firmware do intercomunicador EJEAS V6 PRO+ (Qualcomm QCC512x, núcleo Kalimba). O objetivo é entender e documentar o aplicativo, função por função.

Projeto não oficial, sem vínculo com a EJEAS ou a Qualcomm. Ele **não** contém o firmware nem gera um arquivo para gravar no aparelho.

## Estado
| | 1.4.0 | 1.7.0 |
|---|---|---|
| Funções encontradas | 7.213 | 7.536 |
| Funções com nome | 261 | 242 |
| Textos ligados ao código | 589 de 645 | 558 de 592 |
| Código decodificado | 39% | 39% |

## Como usar
Precisa de Linux, Python 3, `curl` e `unzip`. Não há bibliotecas para instalar.
```bash
./scripts/0_baixar.sh   # baixa os firmwares do link oficial e confere os hashes
./scripts/rodar.sh      # gera particoes/, extraidos/ e mapas/ (alguns segundos)
```
Abra `mapas/mapa_1.7.0.txt` e procure por um texto ou por `func_xxxxxx`:
```
func_002a66<Suspend_phone_music>  tamanho=70  chamada_por=func_002f1c
  002a7e: 6012             if_eq -> L_002aa2
  002a8c: f045 e131        call func_00b4bc
```

## Estrutura
| Caminho | Conteúdo |
|---|---|
| `docs/formato.md` | formato do arquivo e das instruções |
| `docs/funcoes.md` | funções identificadas |
| `scripts/` | download, extração, mapeamento e anotação |
| `scripts/pesquisa/` | testes usados para deduzir e validar o formato (argumento: `particoes`) |
| `firmware/`, `particoes/`, `extraidos/`, `mapas/` | gerados localmente, fora do git |

## Próximos passos
- [ ] Decodificar leitura e escrita de memória
- [ ] Decodificar contas e comparações
- [ ] Mapear a tabela de mensagens da `func_002f1c`
- [ ] Identificar as variáveis globais
- [ ] Parear as funções iguais entre a 1.4.0 e a 1.7.0
- [ ] Gerar pseudocódigo automaticamente

## Cuidados
- O firmware pertence à EJEAS e à Qualcomm. Não envie para o repositório os binários nem os mapas, que contêm o código completo.
- O arquivo parece ser assinado: o aparelho pode recusar um firmware alterado.
