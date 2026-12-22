#include "kalimba.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

u8 *M;
u32 SP = 0x18000, rFlags, ret_rMAC, ret_r1, ret_r2, ret_r3;

int inicia(const char *flash) {
    M = mmap(0, (1ull << 32) + 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    if (M == MAP_FAILED) return -1;
    FILE *f = fopen(flash, "rb");
    if (!f) return -2;
    size_t n = fread(M + 0x78000000u, 1, 0x1000000, f);
    fclose(f);
    return n ? 0 : -3;
}

void parar(const char *motivo) {
    fprintf(stderr, "parou: %s\n", motivo);
    exit(3);
}

funcao_t procura(u32 e) {
    if (e == 0xC) return (funcao_t)copia; /* a unica em modo 32 bits: endereco sem o bit 0 */
    u32 a = 0, b = N_FUNCOES;
    while (a < b) {
        u32 m = (a + b) / 2;
        if (FUNCOES[m].endereco < (e & ~1u)) a = m + 1; else b = m;
    }
    if (!(e & 1) || a == N_FUNCOES || FUNCOES[a].endereco != (e & ~1u)) parar("chamada para endereco que nao e funcao");
    return FUNCOES[a].f;
}

u32 copia(u32 d, u32 o, u32 n) {
    memmove(M + d, M + o, n);
    return d;
}
