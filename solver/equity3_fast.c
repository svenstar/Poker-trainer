/* Preflop all-in equities for every triple of the 169 hand classes (three-way pots), by
 * Monte Carlo: random compatible combos of the three classes, random boards. Reuses the
 * 7-card evaluator of equity_fast.c (checked against cards.py by equity_ties.py --check).
 * Built and driven by solver/equity3.py.
 *
 *   equity3_fast SAMPLES SEED I0 I1 < classes.txt   triples i in [I0, I1) <= j <= k
 * prints "i j k eq_i eq_j eq_k" (ties split). */
#define main equity_fast_main
#include "equity_fast.c"
#undef main

int main(int argc, char **argv) {
    if (argc < 5) {
        fprintf(stderr, "usage: equity3_fast SAMPLES SEED I0 I1 < classes.txt\n");
        return 1;
    }
    long samples = atol(argv[1]);
    uint64_t seed = strtoull(argv[2], 0, 10);
    int i0 = atoi(argv[3]), i1 = atoi(argv[4]);
    for (int h = 0; h < NC; h++) {
        if (scanf("%d", &ncombo[h]) != 1) return 2;
        for (int k = 0; k < ncombo[h]; k++)
            if (scanf("%d %d", &combo[h][k][0], &combo[h][k][1]) != 2) return 2;
    }
    s0 = seed * 0x9E3779B97F4A7C15ull + 1;
    s1 = (seed + 7) * 0xBF58476D1CE4E5B9ull + 3;
    for (int i = 0; i < 20; i++) rnd();
    int cls[3];
    for (cls[0] = i0; cls[0] < i1; cls[0]++)
        for (cls[1] = cls[0]; cls[1] < NC; cls[1]++)
            for (cls[2] = cls[1]; cls[2] < NC; cls[2]++) {
                double share[3] = {0, 0, 0};
                long n = 0, tries = 0;
                while (n < samples && tries < samples * 50) {
                    tries++;
                    int used[52] = {0}, hole[3][2], ok = 1;
                    for (int p = 0; p < 3 && ok; p++) {
                        int c = cls[p], x = (int)below((uint32_t)ncombo[c]);
                        hole[p][0] = combo[c][x][0];
                        hole[p][1] = combo[c][x][1];
                        if (used[hole[p][0]] || used[hole[p][1]]) ok = 0;
                        used[hole[p][0]] = used[hole[p][1]] = 1;
                    }
                    if (!ok) continue;
                    int deck[46], nd = 0;
                    for (int c = 0; c < 52; c++)
                        if (!used[c]) deck[nd++] = c;
                    int h[3][7];
                    for (int p = 0; p < 3; p++) { h[p][0] = hole[p][0]; h[p][1] = hole[p][1]; }
                    for (int k = 0; k < 5; k++) {
                        int r = k + (int)below((uint32_t)(46 - k));
                        int tmp = deck[k]; deck[k] = deck[r]; deck[r] = tmp;
                        h[0][2 + k] = h[1][2 + k] = h[2][2 + k] = deck[k];
                    }
                    uint32_t v[3], best = 0;
                    for (int p = 0; p < 3; p++) { v[p] = eval7(h[p]); if (v[p] > best) best = v[p]; }
                    int nb = (v[0] == best) + (v[1] == best) + (v[2] == best);
                    for (int p = 0; p < 3; p++) if (v[p] == best) share[p] += 1.0 / nb;
                    n++;
                }
                if (n == 0) n = 1, share[0] = share[1] = share[2] = 1.0 / 3;  /* impossible triple */
                printf("%d %d %d %.4f %.4f %.4f\n", cls[0], cls[1], cls[2],
                       share[0] / n, share[1] / n, share[2] / n);
            }
    return 0;
}
