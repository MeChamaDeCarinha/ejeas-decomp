# Funções identificadas (1.7.0)

Nomes vindos dos textos de log. Os papéis marcados com "?" são interpretação.

| Endereço | Nome ou papel |
|---|---|
| `func_07bbf0` | escreve no log |
| `func_077c9a` | envia mensagem? |
| `func_002f1c` | central de mensagens do intercomunicador |
| `func_0027ea`, `func_002860` | áudio do intercomunicador conectado / desconectado |
| `func_0028c4`, `func_00292a` | pede conexão / desconexão do áudio |
| `func_00298a` | volume do intercomunicador |
| `func_002a66`, `func_002aac` | suspende / retoma o áudio do telefone |
| `func_002b68` | roteamento do áudio do intercomunicador |
| `func_002c86` | início do compartilhamento de áudio |
| `func_0036e4`, `func_003872`, `func_00390a` | conectado, desconectado, perda de sinal |
| `func_0037c0`, `func_003d36` | nova tentativa, reconexão |
| `func_003f98`, `func_004124` | pareamento, pareamento concluído |
| `func_00078e` | app EJEAS conectado |
| `func_01835c`, `func_0183ac`, `func_0183e0` | pareamento EUC: início, sucesso, falha |

## Exemplo: `func_002a66`
Os nomes `f_...`, `flags` e `BIT` são provisórios.
```c
void SuspendPhoneMusic(void) {
    log("Suspend phone music\n");
    if (f_004456(0) != 0 && !(flags & BIT)) {
        f_00b4bc();
        /* altera flags */
    }
    f_00b398(2);
}
```
