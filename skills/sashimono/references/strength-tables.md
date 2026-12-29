# What each joint holds at its default size

Written by `bambu-retarget sashimono docs`; change the tools, not this file.

Calculated, not measured: solid walls, parts printed as they lie in the files. Load a print before relying on it.

`breaks`: calculated. `short`: a third of it, for a load of minutes. `lasting`: a sixth, for a load that stays. `free`: only friction holds that motion. For the same shape at k times the size, forces grow with k² and moments with k³; for other proportions run `table`.

## ari-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1000 N | 334 | 167 | 1610 N | 538 | 269 | bending of b |
| push | 10910 N | 3640 | 1820 | 17600 N | 5870 | 2930 | pull of b |
| up | free | free | free | free | free | free | not held |
| down | free | free | free | free | free | free | not held |
| side+ | 1400 N | 466 | 233 | 2250 N | 750 | 375 | bending of b |
| side- | 1400 N | 467 | 234 | 2260 N | 753 | 377 | bending of b |
| bend down | 7.7 N m | 2.57 | 1.28 | 8.92 N m | 2.97 | 1.49 | torsion of b |
| bend up | 7.69 N m | 2.56 | 1.28 | 8.91 N m | 2.97 | 1.49 | torsion of b |
| bend side+ | 10.7 N m | 3.56 | 1.78 | 17.2 N m | 5.74 | 2.87 | bending of b |
| bend side- | 10.7 N m | 3.56 | 1.78 | 17.2 N m | 5.74 | 2.87 | bending of b |
| twist+ | 7.75 N m | 2.58 | 1.29 | 8.03 N m | 2.68 | 1.34 | torsion of a |
| twist- | 7.74 N m | 2.58 | 1.29 | 8.02 N m | 2.67 | 1.34 | torsion of a |

Of an uncut bar: pull 5 %, side+ 20 %, bend down 9 %, bend side+ 11 %, twist+ 17 %

## kama-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1420 N | 474 | 237 | 2290 N | 764 | 382 | bending of b |
| push | 7770 N | 2590 | 1300 | 12530 N | 4180 | 2090 | pull of b |
| up | free | free | free | free | free | free | not held |
| down | free | free | free | free | free | free | not held |
| side+ | 993 N | 331 | 165 | 1600 N | 534 | 267 | bending of b |
| side- | 993 N | 331 | 166 | 1600 N | 534 | 267 | bending of b |
| bend down | 9.93 N m | 3.31 | 1.66 | 11.2 N m | 3.74 | 1.87 | torsion of b |
| bend up | 9.87 N m | 3.29 | 1.65 | 11.1 N m | 3.71 | 1.86 | torsion of b |
| bend side+ | 15 N m | 4.99 | 2.49 | 24.1 N m | 8.05 | 4.02 | bending of b |
| bend side- | 15 N m | 5.01 | 2.51 | 24.2 N m | 8.08 | 4.04 | bending of b |
| twist+ | 6.92 N m | 2.31 | 1.15 | 8.49 N m | 2.83 | 1.41 | torsion of b |
| twist- | 6.93 N m | 2.31 | 1.15 | 8.49 N m | 2.83 | 1.42 | torsion of b |

Of an uncut bar: pull 8 %, side+ 14 %, bend down 11 %, bend side+ 16 %, twist+ 18 %

## koshikake-ari-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 359 N | 120 | 59.8 | 486 N | 162 | 80.9 | torsion of a |
| push | 12850 N | 4280 | 2140 | 20730 N | 6910 | 3460 | bending of b |
| up | 1610 N | 537 | 268 | 2230 N | 743 | 372 | bending of a |
| down | free | free | free | free | free | free | not held |
| side+ | 376 N | 125 | 62.7 | 462 N | 154 | 77 | torsion of a |
| side- | 374 N | 125 | 62.4 | 460 N | 153 | 76.6 | torsion of a |
| bend down | 11.3 N m | 3.77 | 1.89 | 16.6 N m | 5.55 | 2.77 | shear of a |
| bend up | 3.19 N m | 1.06 | 0.532 | 4.18 N m | 1.39 | 0.697 | torsion of a |
| bend side+ | 11.4 N m | 3.8 | 1.9 | 18 N m | 5.99 | 3 | shear of a |
| bend side- | 11.5 N m | 3.83 | 1.91 | 18.1 N m | 6.03 | 3.02 | shear of a |
| twist+ | 3.2 N m | 1.07 | 0.534 | 3.32 N m | 1.11 | 0.553 | torsion of a |
| twist- | 3.18 N m | 1.06 | 0.53 | 3.3 N m | 1.1 | 0.55 | torsion of a |

Of an uncut bar: pull 2 %, side+ 4 %, bend down 17 %, bend side+ 12 %, twist+ 7 %

## koshikake-kama-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 626 N | 209 | 104 | 789 N | 263 | 132 | torsion of a |
| push | 12540 N | 4180 | 2090 | 20230 N | 6740 | 3370 | bending of b |
| up | 1290 N | 428 | 214 | 1870 N | 623 | 312 | bending of a |
| down | free | free | free | free | free | free | not held |
| side+ | 486 N | 162 | 80.9 | 589 N | 196 | 98.1 | torsion of a |
| side- | 486 N | 162 | 81.1 | 590 N | 197 | 98.3 | torsion of a |
| bend down | 17.7 N m | 5.9 | 2.95 | 24.8 N m | 8.27 | 4.14 | shear of a |
| bend up | 5.39 N m | 1.8 | 0.899 | 6.57 N m | 2.19 | 1.1 | torsion of a |
| bend side+ | 12.4 N m | 4.12 | 2.06 | 19.9 N m | 6.65 | 3.32 | bending of a |
| bend side- | 12.4 N m | 4.14 | 2.07 | 20 N m | 6.67 | 3.34 | bending of a |
| twist+ | 3.99 N m | 1.33 | 0.664 | 4.13 N m | 1.38 | 0.688 | torsion of a |
| twist- | 3.99 N m | 1.33 | 0.665 | 4.13 N m | 1.38 | 0.689 | torsion of a |

Of an uncut bar: pull 3 %, side+ 5 %, bend down 25 %, bend side+ 13 %, twist+ 9 %

## sao-shachi-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1120 N | 373 | 186 | 1410 N | 470 | 235 | torsion of a |
| push | 9380 N | 3130 | 1560 | 15130 N | 5040 | 2520 | pull of b |
| up | 704 N | 235 | 117 | 1110 N | 371 | 186 | pull of a |
| down | 1070 N | 357 | 179 | 1500 N | 501 | 250 | bending of a |
| side+ | 880 N | 293 | 147 | 1260 N | 419 | 210 | bending of a |
| side- | 880 N | 293 | 147 | 1260 N | 419 | 210 | bending of a |
| bend down | 10.3 N m | 3.44 | 1.72 | 12.7 N m | 4.23 | 2.11 | PLA: torsion of a; PETG: bending of b |
| bend up | 16.9 N m | 5.63 | 2.82 | 24.4 N m | 8.14 | 4.07 | PLA: bending of a; PETG: torsion of key2, between layers |
| bend side+ | 9.85 N m | 3.28 | 1.64 | 15.7 N m | 5.25 | 2.62 | bending of a |
| bend side- | 9.86 N m | 3.29 | 1.64 | 15.8 N m | 5.25 | 2.63 | bending of a |
| twist+ | 8.13 N m | 2.71 | 1.35 | 8.49 N m | 2.83 | 1.41 | torsion of b |
| twist- | 8.14 N m | 2.71 | 1.36 | 8.5 N m | 2.83 | 1.42 | torsion of b |

Of an uncut bar: pull 5 %, down 22 %, side+ 11 %, bend down 13 %, bend side+ 10 %, twist+ 18 %

## okkake-daisen-tsugi, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2440 N | 812 | 406 | 3930 N | 1310 | 655 | bending of b |
| push | 16530 N | 5510 | 2750 | 26660 N | 8890 | 4440 | pull of b |
| up | 1070 N | 357 | 179 | 1450 N | 484 | 242 | PLA: shear of pin2; PETG: torsion of b |
| down | 1070 N | 358 | 179 | 1450 N | 484 | 242 | PLA: shear of pin2; PETG: torsion of b |
| side+ | 876 N | 292 | 146 | 1410 N | 471 | 235 | bending of b |
| side- | 1110 N | 369 | 184 | 1780 N | 595 | 297 | bending of b |
| bend down | 38.9 N m | 13 | 6.49 | 61.6 N m | 20.5 | 10.3 | bending of b |
| bend up | 38.9 N m | 13 | 6.49 | 61.6 N m | 20.5 | 10.3 | bending of b |
| bend side+ | 33.6 N m | 11.2 | 5.6 | 54.2 N m | 18.1 | 9.03 | bending of a |
| bend side- | 33.6 N m | 11.2 | 5.6 | 54.2 N m | 18.1 | 9.03 | bending of b |
| twist+ | 19.3 N m | 6.42 | 3.21 | 20.7 N m | 6.9 | 3.45 | torsion of a |
| twist- | 19.2 N m | 6.41 | 3.21 | 20.7 N m | 6.9 | 3.45 | torsion of b |

Of an uncut bar: pull 9 %, down 14 %, side+ 8 %, bend down 27 %, bend side+ 24 %, twist+ 22 %

## kanawa-tsugi, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2240 N | 748 | 374 | 3620 N | 1210 | 603 | bending of a |
| push | 17700 N | 5900 | 2950 | 28520 N | 9510 | 4750 | pull of b |
| up | 457 N | 152 | 76.2 | 480 N | 160 | 80 | shear of b |
| down | 462 N | 154 | 77 | 484 N | 161 | 80.7 | shear of a |
| side+ | 491 N | 164 | 81.8 | 599 N | 200 | 99.8 | torsion of b |
| side- | 997 N | 332 | 166 | 1610 N | 536 | 268 | bending of b |
| bend down | 43.5 N m | 14.5 | 7.25 | 48.7 N m | 16.2 | 8.11 | shear of b |
| bend up | 31.5 N m | 10.5 | 5.25 | 50.8 N m | 16.9 | 8.47 | bending of a |
| bend side+ | 41.6 N m | 13.9 | 6.94 | 65.4 N m | 21.8 | 10.9 | bending of a |
| bend side- | 40.7 N m | 13.6 | 6.79 | 64 N m | 21.3 | 10.7 | bending of b |
| twist+ | 23.5 N m | 7.83 | 3.92 | 32.5 N m | 10.8 | 5.42 | PLA: shear of b; PETG: shear of a |
| twist- | 6.27 N m | 2.09 | 1.04 | 7.39 N m | 2.46 | 1.23 | torsion of b |

Of an uncut bar: pull 8 %, down 5 %, side+ 3 %, bend down 22 %, bend side+ 29 %, twist+ 35 %

## chigiri, section 40 x 10 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 666 N | 222 | 111 | 1020 N | 338 | 169 | bending of key |
| push | 5010 N | 1670 | 835 | 8080 N | 2690 | 1350 | pull of b |
| up | 445 N | 148 | 74.1 | 700 N | 233 | 117 | bending of b; key must not slide out |
| down | free | free | free | free | free | free | not held |
| side+ | 657 N | 219 | 109 | 839 N | 280 | 140 | PLA: shear of key; PETG: torsion of key |
| side- | 649 N | 216 | 108 | 826 N | 275 | 138 | PLA: shear of key; PETG: torsion of key |
| bend down | 7.29 N m | 2.43 | 1.21 | 11.4 N m | 3.81 | 1.91 | pull of key |
| bend up | 2.97 N m | 0.99 | 0.495 | 4.4 N m | 1.47 | 0.734 | bending of key |
| bend side+ | 15.8 N m | 5.26 | 2.63 | 25.5 N m | 8.49 | 4.25 | bending of key |
| bend side- | 15.8 N m | 5.26 | 2.63 | 25.4 N m | 8.48 | 4.24 | bending of key |
| twist+ | 2.23 N m | 0.745 | 0.372 | 2.33 N m | 0.777 | 0.389 | torsion of key |
| twist- | 2.23 N m | 0.743 | 0.372 | 2.33 N m | 0.776 | 0.388 | torsion of key |

Of an uncut bar: pull 5 %, side+ 11 %, bend down 34 %, bend side+ 19 %, twist+ 12 %

## suitsuki-zan, section 14 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 659 N | 220 | 110 | 1050 N | 351 | 175 | bending of a |
| push | 712 N | 237 | 119 | 1130 N | 376 | 188 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 12.2 N | 4.05 | 2.03 | 19.6 N | 6.53 | 3.27 | bending of a |
| side+ | 593 N | 198 | 98.8 | 956 N | 319 | 159 | bending of a |
| side- | 2890 N | 964 | 482 | 3340 N | 1110 | 557 | torsion of a |
| bend down | 10.9 N m | 3.63 | 1.81 | 11.7 N m | 3.9 | 1.95 | torsion of a |
| bend up | 9.98 N m | 3.33 | 1.66 | 11.5 N m | 3.83 | 1.91 | torsion of a |
| bend side+ | 2.07 N m | 0.69 | 0.345 | 3.34 N m | 1.11 | 0.556 | bending of a |
| bend side- | 6.39 N m | 2.13 | 1.07 | 7.63 N m | 2.54 | 1.27 | PLA: bending of a; PETG: torsion of b |
| twist+ | 15.4 N m | 5.15 | 2.57 | 16.2 N m | 5.4 | 2.7 | PLA: torsion of b; PETG: torsion of a |
| twist- | 17.3 N m | 5.78 | 2.89 | 18.3 N m | 6.09 | 3.04 | torsion of b |

Of an uncut bar: pull 4 %, down 0 %, side+ 10 %, bend down 5 %, bend side+ 6 %, twist+ 28 %

## oire-ari-kake, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1510 N | 502 | 251 | 2100 N | 699 | 349 | PLA: bending of b; PETG: torsion of b |
| push | 5240 N | 1750 | 873 | 7820 N | 2610 | 1300 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 2800 N | 934 | 467 | 3000 N | 999 | 500 | torsion of a |
| side+ | 1450 N | 482 | 241 | 1920 N | 639 | 320 | PLA: bending of b; PETG: torsion of b |
| side- | 1440 N | 481 | 241 | 1910 N | 638 | 319 | PLA: bending of b; PETG: torsion of b |
| bend down | 37.3 N m | 12.4 | 6.21 | 49.9 N m | 16.6 | 8.31 | PLA: bending of a; PETG: torsion of a |
| bend up | 18.8 N m | 6.27 | 3.13 | 25.1 N m | 8.38 | 4.19 | torsion of b |
| bend side+ | 24.2 N m | 8.05 | 4.03 | 39 N m | 13 | 6.49 | bending of b |
| bend side- | 24.1 N m | 8.05 | 4.02 | 38.9 N m | 13 | 6.49 | bending of b |
| twist+ | 17.2 N m | 5.74 | 2.87 | 17.4 N m | 5.82 | 2.91 | crushing of a |
| twist- | 17.2 N m | 5.74 | 2.87 | 17.4 N m | 5.82 | 2.91 | crushing of a |

Of an uncut bar: pull 5 %, down 30 %, side+ 11 %, bend down 22 %, bend side+ 17 %, twist+ 19 %

## sage-kama, section 12 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 748 N | 249 | 125 | 1210 N | 402 | 201 | bending of wedge |
| push | 6520 N | 2170 | 1090 | 9850 N | 3280 | 1640 | PLA: bending of a; PETG: crushing of a |
| up | 780 N | 260 | 130 | 1260 N | 419 | 210 | bending of b |
| down | 748 N | 249 | 125 | 1210 N | 402 | 201 | bending of b |
| side+ | 610 N | 203 | 102 | 841 N | 280 | 140 | bending of b |
| side- | 610 N | 203 | 102 | 841 N | 280 | 140 | bending of b |
| bend down | 13.4 N m | 4.47 | 2.24 | 21.6 N m | 7.21 | 3.61 | bending of b |
| bend up | 13.8 N m | 4.59 | 2.29 | 22.2 N m | 7.4 | 3.7 | bending of b |
| bend side+ | 10.6 N m | 3.53 | 1.76 | 17.1 N m | 5.69 | 2.85 | bending of b |
| bend side- | 10.6 N m | 3.53 | 1.76 | 17.1 N m | 5.69 | 2.85 | bending of b |
| twist+ | 7.33 N m | 2.44 | 1.22 | 7.59 N m | 2.53 | 1.27 | torsion of b |
| twist- | 7.33 N m | 2.44 | 1.22 | 7.59 N m | 2.53 | 1.27 | torsion of b |

Of an uncut bar: pull 7 %, down 17 %, side+ 21 %, bend down 24 %, bend side+ 47 %, twist+ 39 %

## komisen-hozo, section 12 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 967 N | 322 | 161 | 1060 N | 354 | 177 | PLA: shear of pin; PETG: bending of pin |
| push | 2980 N | 993 | 496 | 4800 N | 1600 | 801 | PLA: bending of a; PETG: crushing of a |
| up | 1560 N | 520 | 260 | 2520 N | 839 | 419 | bending of b |
| down | 1560 N | 520 | 260 | 2520 N | 839 | 419 | bending of b |
| side+ | 979 N | 326 | 163 | 1450 N | 483 | 242 | bending of b |
| side- | 979 N | 326 | 163 | 1450 N | 483 | 242 | bending of b |
| bend down | 28.1 N m | 9.36 | 4.68 | 45.2 N m | 15.1 | 7.54 | bending of b |
| bend up | 28.1 N m | 9.36 | 4.68 | 45.2 N m | 15.1 | 7.54 | bending of b |
| bend side+ | 14.3 N m | 4.75 | 2.38 | 17.3 N m | 5.77 | 2.89 | bending of b |
| bend side- | 14.3 N m | 4.75 | 2.38 | 17.3 N m | 5.77 | 2.89 | bending of b |
| twist+ | 7.95 N m | 2.65 | 1.32 | 8.23 N m | 2.74 | 1.37 | torsion of b |
| twist- | 7.95 N m | 2.65 | 1.32 | 8.23 N m | 2.74 | 1.37 | torsion of b |

Of an uncut bar: pull 6 %, down 36 %, side+ 36 %, bend down 50 %, bend side+ 48 %, twist+ 42 %

## ai-gaki, section 20 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 820 N | 273 | 137 | 1120 N | 373 | 186 | PLA: bending of b; PETG: torsion of a |
| push | 884 N | 295 | 147 | 1120 N | 373 | 186 | torsion of a |
| up | free | free | free | free | free | free | not held |
| down | 880 N | 293 | 147 | 1270 N | 423 | 211 | bending of b |
| side+ | 837 N | 279 | 140 | 1050 N | 352 | 176 | torsion of b |
| side- | 837 N | 279 | 140 | 1050 N | 352 | 176 | torsion of b |
| bend down | 7.77 N m | 2.59 | 1.29 | 8.58 N m | 2.86 | 1.43 | PLA: bending of b; PETG: torsion of a |
| bend up | 4.33 N m | 1.44 | 0.722 | 6.99 N m | 2.33 | 1.17 | bending of b |
| bend side+ | 12.1 N m | 4.03 | 2.01 | 19.5 N m | 6.5 | 3.25 | bending of b |
| bend side- | 12.1 N m | 4.03 | 2.01 | 19.5 N m | 6.5 | 3.25 | bending of b |
| twist+ | 4.59 N m | 1.53 | 0.765 | 7.4 N m | 2.47 | 1.23 | bending of a |
| twist- | 7.88 N m | 2.63 | 1.31 | 8.16 N m | 2.72 | 1.36 | torsion of b |

Of an uncut bar: pull 6 %, down 28 %, side+ 14 %, bend down 13 %, bend side+ 29 %, twist+ 27 %

## mitsu-kude, section 4 x 12 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 41.5 N | 13.8 | 6.91 | 60.4 N | 20.1 | 10.1 | bending of a |
| push | 57.8 N | 19.3 | 9.64 | 82.9 N | 27.6 | 13.8 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 110 N | 36.7 | 18.4 | 134 N | 44.8 | 22.4 | PLA: bending of a; PETG: torsion of b |
| side+ | 113 N | 37.7 | 18.9 | 167 N | 55.6 | 27.8 | bending of b |
| side- | 41 N | 13.7 | 6.83 | 63 N | 21 | 10.5 | bending of a |
| bend down | 0.172 N m | 0.0574 | 0.0287 | 0.239 N m | 0.0796 | 0.0398 | bending of a |
| bend up | 0.22 N m | 0.0734 | 0.0367 | 0.351 N m | 0.117 | 0.0586 | bending of b |
| bend side+ | 0.186 N m | 0.062 | 0.031 | 0.243 N m | 0.081 | 0.0405 | PLA: bending of c; PETG: torsion of c |
| bend side- | 0.186 N m | 0.062 | 0.031 | 0.276 N m | 0.092 | 0.046 | bending of a |
| twist+ | 0.12 N m | 0.04 | 0.02 | 0.187 N m | 0.0624 | 0.0312 | bending of a |
| twist- | 0.194 N m | 0.0646 | 0.0323 | 0.254 N m | 0.0847 | 0.0424 | PLA: bending of b; PETG: torsion of b |

Of an uncut bar: pull 3 %, down 25 %, side+ 18 %, bend down 5 %, bend side+ 15 %, twist+ 21 %

## ishidatami-gumi, section 8 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | free | free | free | free | free | free | not held |
| push | 2020 N | 674 | 337 | 2490 N | 829 | 414 | shear of a |
| up | 1330 N | 445 | 222 | 2100 N | 700 | 350 | bending of b |
| down | 1330 N | 445 | 222 | 2100 N | 700 | 350 | bending of b |
| side+ | free | free | free | free | free | free | not held |
| side- | 1500 N | 499 | 250 | 1860 N | 621 | 310 | PLA: bending of b; PETG: shear of b |
| bend down | 4.96 N m | 1.65 | 0.827 | 5.31 N m | 1.77 | 0.885 | PLA: bending of a; PETG: torsion of a |
| bend up | 4.96 N m | 1.65 | 0.827 | 5.31 N m | 1.77 | 0.885 | PLA: bending of a; PETG: torsion of a |
| bend side+ | free | free | free | free | free | free | not held |
| bend side- | free | free | free | free | free | free | not held |
| twist+ | 4.69 N m | 1.56 | 0.781 | 4.86 N m | 1.62 | 0.809 | torsion of b |
| twist- | 4.69 N m | 1.56 | 0.781 | 4.86 N m | 1.62 | 0.809 | torsion of b |

Of an uncut bar: down 23 %, bend down 2 %, twist+ 24 %

## ari-gumi, section 8 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 455 N | 152 | 75.9 | 728 N | 243 | 121 | bending of a |
| push | 1480 N | 492 | 246 | 1810 N | 604 | 302 | PLA: bending of b; PETG: shear of b |
| up | 1330 N | 444 | 222 | 1950 N | 651 | 326 | bending of b |
| down | 1340 N | 448 | 224 | 1970 N | 657 | 328 | bending of b |
| side+ | 1450 N | 484 | 242 | 1790 N | 598 | 299 | PLA: bending of a; PETG: shear of a |
| side- | free | free | free | free | free | free | not held |
| bend down | 11.2 N m | 3.73 | 1.87 | 14.9 N m | 4.97 | 2.49 | bending of b |
| bend up | 11.3 N m | 3.76 | 1.88 | 14.9 N m | 4.95 | 2.48 | bending of b |
| bend side+ | 1.62 N m | 0.539 | 0.269 | 2.54 N m | 0.848 | 0.424 | bending of b |
| bend side- | 2.67 N m | 0.891 | 0.446 | 4.04 N m | 1.35 | 0.674 | bending of b |
| twist+ | 3.43 N m | 1.14 | 0.571 | 5.19 N m | 1.73 | 0.865 | PLA: torsion of a; PETG: bending of b |
| twist- | 3.43 N m | 1.14 | 0.572 | 5.22 N m | 1.74 | 0.87 | PLA: torsion of a; PETG: bending of b |

Of an uncut bar: pull 3 %, down 21 %, side+ 33 %, bend down 6 %, bend side+ 8 %, twist+ 26 %

## kakushi-ari, section 8 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2100 N | 699 | 350 | 2580 N | 859 | 429 | PLA: bending of b; PETG: shear of b |
| push | 2100 N | 699 | 350 | 2580 N | 859 | 429 | PLA: bending of b; PETG: shear of b |
| up | 2610 N | 871 | 436 | 3790 N | 1260 | 632 | shear of b |
| down | 2610 N | 871 | 436 | 3790 N | 1260 | 632 | shear of b |
| side+ | 2130 N | 710 | 355 | 2660 N | 885 | 443 | PLA: bending of a; PETG: shear of a |
| side- | free | free | free | free | free | free | not held |
| bend down | 8.04 N m | 2.68 | 1.34 | 8.33 N m | 2.78 | 1.39 | torsion of b |
| bend up | 8.04 N m | 2.68 | 1.34 | 8.33 N m | 2.78 | 1.39 | torsion of b |
| bend side+ | 8.49 N m | 2.83 | 1.41 | 10.1 N m | 3.36 | 1.68 | PLA: shear of b; PETG: crushing of b |
| bend side- | 9.55 N m | 3.18 | 1.59 | 10.1 N m | 3.36 | 1.68 | PLA: shear of b; PETG: crushing of b |
| twist+ | 8.76 N m | 2.92 | 1.46 | 9.13 N m | 3.04 | 1.52 | PLA: shear of b; PETG: torsion of a |
| twist- | 8.76 N m | 2.92 | 1.46 | 9.13 N m | 3.04 | 1.52 | PLA: shear of b; PETG: torsion of a |

Of an uncut bar: pull 11 %, down 41 %, side+ 50 %, bend down 3 %, bend side+ 32 %, twist+ 46 %

## tome-aikaki, section 30 x 12 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 180 N | 59.9 | 30 | 222 N | 74.2 | 37.1 | shear of pin2 |
| push | 2340 N | 781 | 390 | 3520 N | 1170 | 587 | PLA: bending of a; PETG: shear of a |
| up | free | free | free | free | free | free | not held |
| down | 305 N | 102 | 50.9 | 459 N | 153 | 76.4 | bending of b |
| side+ | 344 N | 115 | 57.3 | 368 N | 123 | 61.3 | shear of pin2 |
| side- | 414 N | 138 | 68.9 | 508 N | 169 | 84.7 | torsion of b |
| bend down | 2.27 N m | 0.756 | 0.378 | 3.64 N m | 1.21 | 0.607 | bending of pin2 |
| bend up | 1.17 N m | 0.39 | 0.195 | 1.84 N m | 0.613 | 0.306 | bending of pin2 |
| bend side+ | 1.55 N m | 0.515 | 0.258 | 1.89 N m | 0.629 | 0.315 | PLA: bending of b; PETG: shear of pin2 |
| bend side- | 7.29 N m | 2.43 | 1.21 | 10.3 N m | 3.42 | 1.71 | shear of pin2 |
| twist+ | 1.27 N m | 0.424 | 0.212 | 1.99 N m | 0.664 | 0.332 | bending of pin2 |
| twist- | 0.966 N m | 0.322 | 0.161 | 1.36 N m | 0.453 | 0.226 | PLA: bending of pin2; PETG: shear of pin2 |

Of an uncut bar: pull 1 %, down 11 %, side+ 5 %, bend down 10 %, bend side+ 2 %, twist+ 10 %

## sanpo-dome, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 746 N | 249 | 124 | 773 N | 258 | 129 | bending of a, between layers |
| push | 1470 N | 488 | 244 | 1520 N | 506 | 253 | bending of a, between layers |
| up | free | free | free | free | free | free | not held |
| down | 971 N | 324 | 162 | 1010 N | 335 | 168 | bending of b, between layers |
| side+ | 989 N | 330 | 165 | 1020 N | 342 | 171 | torsion of b, between layers |
| side- | 722 N | 241 | 120 | 747 N | 249 | 125 | torsion of b, between layers |
| bend down | 6.95 N m | 2.32 | 1.16 | 7.2 N m | 2.4 | 1.2 | bending of a, between layers |
| bend up | 8.05 N m | 2.68 | 1.34 | 8.34 N m | 2.78 | 1.39 | bending of b, between layers |
| bend side+ | 7.05 N m | 2.35 | 1.18 | 7.31 N m | 2.44 | 1.22 | torsion of a, between layers |
| bend side- | 7.04 N m | 2.35 | 1.17 | 7.29 N m | 2.43 | 1.21 | torsion of a, between layers |
| twist+ | 8.39 N m | 2.8 | 1.4 | 8.69 N m | 2.9 | 1.45 | bending of a, between layers |
| twist- | 4.62 N m | 1.54 | 0.77 | 4.79 N m | 1.6 | 0.798 | torsion of c, between layers |

Of an uncut bar: pull 3 %, down 10 %, side+ 10 %, bend down 6 %, bend side+ 6 %, twist+ 9 %
