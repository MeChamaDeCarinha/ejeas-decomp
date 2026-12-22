# EJEAS V6 PRO+ decomp

Engenharia reversa do firmware do intercomunicador EJEAS V6 PRO+ (Qualcomm QCC512x, núcleo Kalimba). O objetivo é entender e documentar o aplicativo, função por função.

Projeto não oficial, sem vínculo com a EJEAS ou a Qualcomm. Ele **não** contém o firmware nem gera um arquivo para gravar no aparelho.

## Estado
Todas as funções das duas versões têm pseudo-C, gerado por script.

| | 1.4.0 | 1.7.0 |
|---|---|---|
| Funções | 7.565 | 7.910 |
| Funções com nome vindo dos logs | 267 | 248 |
| Instruções | 192.617 | 203.678 |
| Instruções sem significado confirmado | 103 (0,05%) | 104 (0,05%) |

O que **não** dá para recuperar: o código-fonte original, os nomes das variáveis e os comentários. O pseudo-C serve para ler e entender, não compila. O decomp cobre o aplicativo (partição 9); a partição 5, provavelmente o sistema da Qualcomm, ficou de fora.

### Como o resultado foi conferido
| Teste | Resultado |
|---|---|
| O SHA-256 de dentro do firmware, executado pelo decodificador, contra o do Python | 10 de 10 iguais |
| Cada bloco executado com valores aleatórios: instruções contra pseudo-C | 0 diferenças em 87.810 blocos |
| Desvios refeitos a partir do pseudo-C contra os saltos originais | 0 divergências |
| Saltos que caem no início de uma instrução | 100% |
| Argumentos dos logs contra o formato do texto (`%d`, `%s`), 1.7.0 | 464 de 466 |

Os dois primeiros testes provam contas, memória, laços e saltos comuns. Instruções raras (acumulador de 72 bits, inicialização) têm menos evidência.

## Como usar
Precisa de Linux, Python 3, `curl` e `unzip`. Não há bibliotecas para instalar.
```bash
./scripts/0_baixar.sh   # baixa os firmwares do link oficial e confere os hashes
./scripts/rodar.sh      # gera decomp/, mapas/, particoes/ e extraidos/ e roda os testes (cerca de 20 s)
```
Abra `decomp/v6pro_plus_1.7.0.c` e procure por um texto, um endereço ou `func_xxxxxx`:
```c
/* 002a66, 70 bytes; chamada por func_002f1c */
u32 Suspend_phone_music__002a66(void) {
    log_printf("Suspend phone music\n");
    r0 = func_004456(0);
    if (r0 != 0) {
        if (((g_1071a.u16 >> 1) & 1) == 0) {
            func_00b4bc();
            g_1071a.u16 = ((g_1071a.u16 & -3) | 2);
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
| `g_1071a.u16` | variável global no endereço 0x1071a, lida com 16 bits |
| `local_20`, `pilha_4` | variável local; parâmetro recebido pela pilha |
| `U8(x)`, `S16(x)`, `U32(x)` | memória no endereço `x` |
| `repete (n) {` | laço de hardware |
| `(u32)a < (u32)b` | comparação sem sinal |
| `cmp_a`, `arg1` | valor guardado antes de mudar |
| `empilha(x)` | argumento de uma chamada que está em outro bloco |
| `op_xxx(...)`, `op(...)` | instrução sem significado confirmado |

## Estrutura
| Caminho | Conteúdo |
|---|---|
| `docs/formato.md` | formato do arquivo e das instruções |
| `docs/funcoes.md` | funções identificadas |
| `scripts/kalimba.py` | decodificador das instruções |
| `scripts/programa.py` | separa funções, textos e nomes |
| `scripts/6_decompilar.py` | gera o pseudo-C |
| `scripts/5_conferir.py`, `scripts/7_verificar.py` | testes |
| `scripts/pesquisa/` | experimentos que deduziram o formato e a prova com SHA-256 (argumento: `particoes`) |
| `firmware/`, `particoes/`, `extraidos/`, `mapas/`, `decomp/` | gerados localmente, fora do git |

## Ideias para continuar
- [ ] Dar nomes às funções e variáveis globais mais usadas
- [ ] Parear as funções iguais entre a 1.4.0 e a 1.7.0

## Cuidados
- O firmware pertence à EJEAS e à Qualcomm. Não envie para o repositório os binários, os mapas nem o `decomp/`, que contêm o código completo.
- O arquivo parece ser assinado: o aparelho pode recusar um firmware alterado.
