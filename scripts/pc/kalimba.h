/* Apoio para compilar e rodar no PC o C gerado por scripts/6_decompilar.py.
   A memoria do aparelho (4 GB de enderecos) e um bloco reservado em M; so o que for usado ocupa espaco. */
#ifndef KALIMBA_H
#define KALIMBA_H
#include <stdint.h>

typedef uint8_t u8 __attribute__((may_alias));
typedef uint16_t u16 __attribute__((may_alias, aligned(1)));
typedef uint32_t u32;
typedef int32_t s32;
typedef uint32_t m32 __attribute__((may_alias, aligned(1)));
typedef int64_t s64;
typedef uint64_t u64;
typedef __int128 acc; /* acumulador de 72 bits */

extern u8 *M;
extern u32 SP, rFlags; /* topo da pilha e registrador de estado */
extern u32 ret_rMAC, ret_r1, ret_r2, ret_r3; /* 2o valor devolvido por algumas funcoes (64 bits) */

/* leitura (valor de 32 bits) e escrita */
#define U8(e) ((u32)M[(u32)(e)])
#define S8(e) ((u32)(s32)(int8_t)M[(u32)(e)])
#define U16(e) ((u32) * (u16 *)(M + (u32)(e)))
#define S16(e) ((u32)(s32)(int16_t) * (u16 *)(M + (u32)(e)))
#define U32(e) (*(m32 *)(M + (u32)(e)))
#define W8(e) M[(u32)(e)]
#define W16(e) (*(u16 *)(M + (u32)(e)))
#define EXT_S8(x) ((u32)(s32)(int8_t)(x))
#define EXT_S16(x) ((u32)(s32)(int16_t)(x))
#define EXT_U8(x) ((u32)(uint8_t)(x))
#define EXT_U16(x) ((u32)(uint16_t)(x))

/* deslocamentos: quantidade negativa inverte o sentido, como no processador */
#define SAR(x, n) ((u32)((s32)(x) >> (n)))
static inline u32 LSL(u32 x, s32 n) { return n >= 32 || n <= -32 ? 0 : n >= 0 ? x << n : x >> -n; }
static inline u32 ASL(u32 x, s32 n) {
    return n >= 32 ? 0 : n >= 0 ? x << n : (u32)((s32)x >> (n < -31 ? 31 : -n));
}
static inline u32 DIV(s32 a, s32 b) { return b ? (u32)((s64)a / b) : 0; }
static inline u32 RESTO(s32 a, s32 b) { return b ? (u32)((s64)a % b) : 0; }
static inline u32 vai_um(u32 a, u32 b, u32 c) { return (u32)(((u64)a + b + c) >> 32); }
static inline u32 empresta(u32 a, u32 b, u32 c) { return (u64)a < (u64)b + c; }

/* acumulador: alta (8 bits com sinal), meio e baixa (32 bits cada); um registrador comum entra no meio */
static inline acc acc72(acc x) { return (acc)((unsigned __int128)x << 56) >> 56; }
#define MASC72 ((((unsigned __int128)1) << 72) - 1)
static inline acc acc_de(u32 x) { return (acc)(s32)x * ((acc)1 << 32); }
static inline u32 parte_alta(acc x) { return (u32)(s32)(x >> 64); }
static inline u32 parte_meio(acc x) { return (u32)(x >> 32); }
static inline u32 parte_baixa(acc x) { return (u32)x; }
static inline acc acc_alta(acc x, u32 v) { return acc72((acc)((unsigned __int128)v << 64) | (x & (acc)0xFFFFFFFFFFFFFFFFull)); }
static inline acc acc_meio(acc x, u32 v) { return (x & ~((acc)0xFFFFFFFFu << 32)) | ((acc)v << 32); }
static inline acc acc_baixa(acc x, u32 v) { return (x & ~(acc)0xFFFFFFFFu) | v; }
static inline acc acc_esq(acc x, int n) { return n > 71 ? 0 : acc72((acc)((unsigned __int128)x << n)); }
static inline acc acc_dir(acc x, int n) { return n > 71 ? 0 : acc72((acc)(((unsigned __int128)x & MASC72) >> n)); }
static inline acc acc_dirs(acc x, int n) { return x >> (n > 71 ? 71 : n); }
static inline acc acc_soma(acc a, acc b) { return acc72(a + b); }
static inline s32 acc_sinal(acc x) { return (x > 0) - (x < 0); }
/* multiplicacao fracionaria: o produto entra deslocado 1 bit */
static inline acc acc_mul_uu(u32 a, u32 b) { return acc72((acc)a * b * 2); }
static inline acc acc_mul_us(u32 a, u32 b) { return acc72((acc)a * (s32)b * 2); }
static inline acc acc_mul_su(u32 a, u32 b) { return acc72((acc)(s32)a * b * 2); }
static inline acc acc_mul_ss(u32 a, u32 b) { return acc72((acc)(s32)a * (s32)b * 2); }

static inline u32 DIV64(acc a, s32 b) { return b ? (u32)((s64)a / b) : 0; }
static inline u32 RESTO64(acc a, s32 b) { return b ? (u32)((s64)a % b) : 0; }

/* argumentos na pilha; o primeiro da lista fica no topo */
#define EMPILHA(x) do { u32 v_ = (x); U32(SP) = v_; SP += 4; } while (0)
static inline u32 poe_pilha(const u32 *a, u32 n) {
    for (u32 k = 0; k < n; k++) U32(SP + 4 * k) = a[n - 1 - k];
    SP += 4 * n;
    return 4 * n;
}
#define LISTA_(...) ((const u32[]){__VA_ARGS__}), sizeof((const u32[]){__VA_ARGS__}) / 4
#define COM_PILHA(ch, ...) ({ u32 n_ = poe_pilha(LISTA_(__VA_ARGS__)); u32 r_ = ch; SP -= n_; r_; })
#define COM_PILHA_(ch, ...) do { u32 n_ = poe_pilha(LISTA_(__VA_ARGS__)); ch; SP -= n_; } while (0)
#define LOG(...) COM_PILHA_(log_printf(), __VA_ARGS__)

#define repete(n) for (u32 vezes_ = (n); vezes_; vezes_--)
#define TXT(endereco, texto) ((u32)(endereco)) /* o texto e so para leitura; os bytes estao na flash */
#define INCERTO(x) (x) /* valor deduzido, sem confirmacao */

typedef u32 (*funcao_t)(u32, u32, u32, u32);
typedef struct { u32 endereco; funcao_t f; } entrada_t;
extern const entrada_t FUNCOES[];
extern const u32 N_FUNCOES;
funcao_t procura(u32 endereco);
#define CHAMA(e, a, b, c, d) procura(e)(a, b, c, d)

void parar(const char *motivo) __attribute__((noreturn));
#define NAO_TRADUZIDA(t) parar("instrucao sem traducao: " t)
#define CONDICAO_DESCONHECIDA (parar("condicao desconhecida"), 0u)
u32 copia(u32 destino, u32 origem, u32 n); /* memcpy de 32 bits em 0x00000c */
int inicia(const char *flash);             /* reserva a memoria e carrega a particao 9 */
#endif
