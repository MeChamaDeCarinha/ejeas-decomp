# Funções identificadas (1.7.0)

Nomes vindos dos textos de log. Os papéis marcados com "?" são interpretação.

| Endereço                                    | Nome ou papel                                      |
| ------------------------------------------- | -------------------------------------------------- |
| `func_07bbf0`                               | escreve no log (`log_printf` no C)                 |
| `func_002f1c`                               | central de mensagens do intercomunicador           |
| `func_0027ea`, `func_002860`                | áudio do intercomunicador conectado / desconectado |
| `func_0028c4`, `func_00292a`                | pede conexão / desconexão do áudio                 |
| `func_00298a`                               | volume do intercomunicador                         |
| `func_002a66`, `func_002aac`                | suspende / retoma o áudio do telefone              |
| `func_002b68`                               | roteamento do áudio do intercomunicador            |
| `func_002c86`                               | início do compartilhamento de áudio                |
| `func_0036e4`, `func_003872`, `func_00390a` | conectado, desconectado, perda de sinal            |
| `func_0037c0`, `func_003d36`                | nova tentativa, reconexão                          |
| `func_003f98`, `func_004124`                | pareamento, pareamento concluído                   |
| `func_00078e`                               | app EJEAS conectado                                |
| `func_01835c`, `func_0183ac`, `func_0183e0` | pareamento EUC: início, sucesso, falha             |

## Biblioteca

Identificadas pelo comportamento no C.

| Endereço                                    | Papel                                                                    |
| ------------------------------------------- | ------------------------------------------------------------------------ |
| `func_076dd4`, `func_076d78`                | `malloc` (trava se faltar memória) / `free`                              |
| `func_076c82`                               | `memmove`                                                                |
| `func_07dd0c`                               | zera um trecho de memória                                                |
| `func_0778aa`, `func_077c9a`                | envia mensagem agora / com atraso em ms: (tarefa, código, dados, atraso) |
| `func_077f5e`                               | cancela todas as mensagens de um código; devolve quantas eram            |
| `func_07de54`                               | SHA-256: (dados, tamanho, saída)                                         |
| `func_07bbfe`, `func_07bc64`                | `sprintf` (formato e valores na pilha) / núcleo do `printf`              |
| `func_07d130`, `func_07dc08`, `func_07d84a` | soma, subtração e multiplicação de `double`                              |
| `func_07dbac`, `func_07dc86`, `func_07db82` | inteiro para `double`, com e sem sinal; troca de sinal                   |
| `func_07de04`, `func_07de22`                | divisão e resto de 32 bits sem sinal                                     |
| `func_07dd18`, `func_000394`                | divisão de 64 bits com sinal; de 64 por 32 bits                          |
| `func_06e500`                               | multiplicação modular de 2048 bits do RSA (Montgomery)                   |

## Atualização e validação do firmware

Confere a imagem recebida antes de instalar. Detalhes em [formato.md](formato.md#atualização-e-validação).

| Endereço                     | Papel                                                         |
| ---------------------------- | ------------------------------------------------------------- |
| `func_0601c0`                | máquina de estados da atualização (GAIA Upgrade)              |
| `func_060654`                | trata as mensagens `0x302`/`0x40a`: valida e, se OK, confirma |
| `func_061648`                | valida o firmware: SHA-256 + assinatura RSA-2048 PSS          |
| `func_0617f2`                | verificação da assinatura (EMSA-PSS-VERIFY)                   |
| `func_0619f6`                | máscara MGF1 do PSS                                           |
| `func_06c328`                | RSA: `s^65537 mod n` (módulo em `0x7808d5ec`)                 |
| `func_07a982`, `func_06199a` | calculam SHA-256 de um trecho (operação do chip)              |

## Mensagens do intercomunicador (`func_002f1c`)

| Código | Ação                                   |
| ------ | -------------------------------------- |
| 1      | cancela o pareamento                   |
| 10, 11 | pede conexão / desconexão do áudio     |
| 16     | muda o volume                          |
| 19     | reconecta                              |
| 27, 28 | suspende / retoma a música do telefone |
| 29     | inicia o compartilhamento de áudio     |

## Defeito encontrado no firmware

Em `0x00181e` (1.7.0), o log `Ejeas_APP_CMD_GET_BT_MUSIC_PLAY_STATE:%d,%d` pede dois valores e recebe um. O segundo número impresso é lixo da pilha. Só afeta o log.
