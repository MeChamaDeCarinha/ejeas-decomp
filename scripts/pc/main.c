/* Chama uma funcao do firmware compilado: programa particao9.bin endereco [r0 r1 r2 r3] */
#include "kalimba.h"
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    if (argc < 2 || inicia(argv[1])) {
        fprintf(stderr, "uso: %s particoes/p9_170.bin [endereco r0 r1 r2 r3]\n", argv[0]);
        return 1;
    }
    if (argc < 3) {
        printf("%u funcoes compiladas\n", N_FUNCOES);
        return 0;
    }
    u32 r[5] = {0};
    for (int k = 2; k < argc && k < 7; k++) r[k - 2] = strtoul(argv[k], 0, 0);
    u32 v = CHAMA(r[0] | 1, r[1], r[2], r[3], r[4]);
    printf("r0 = 0x%08x  r1 = 0x%08x\n", v, ret_r1);
    return 0;
}
