# What each joint holds at its default size

Written by `bambu-retarget sashimono docs`; change the tools, not this file.

Calculated, not measured: solid walls, parts printed as they lie in the files. Load a print before relying on it.

`breaks`: calculated. `short`: a third of it, for a load of minutes. `lasting`: a sixth, for a load that stays. `free`: only friction holds that motion. For the same shape at k times the size, forces grow with k² and moments with k³; for other proportions run `table`.

## dovetail-splice, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1000 N | 334 | 167 | 1610 N | 538 | 269 | bending of b |
| push | 10910 N | 3640 | 1820 | 17600 N | 5870 | 2930 | pull of b |
| up | free | free | free | free | free | free | not held |
| down | free | free | free | free | free | free | not held |
| side+ | 1400 N | 466 | 233 | 2250 N | 750 | 375 | bending of b |
| side- | 1400 N | 467 | 234 | 2260 N | 753 | 377 | bending of b |
| bend down | 7.97 N m | 2.66 | 1.33 | 9.35 N m | 3.12 | 1.56 | torsion of b |
| bend up | 8.01 N m | 2.67 | 1.34 | 9.35 N m | 3.12 | 1.56 | torsion of b |
| bend side+ | 10.7 N m | 3.56 | 1.78 | 17.2 N m | 5.74 | 2.87 | bending of b |
| bend side- | 10.7 N m | 3.56 | 1.78 | 17.2 N m | 5.74 | 2.87 | bending of b |
| twist+ | 7.86 N m | 2.62 | 1.31 | 8.14 N m | 2.71 | 1.36 | torsion of a |
| twist- | 7.84 N m | 2.61 | 1.31 | 8.13 N m | 2.71 | 1.35 | torsion of a |

Of an uncut bar: pull 5 %, side+ 20 %, bend down 9 %, bend side+ 11 %, twist+ 17 %

## gooseneck-splice, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1420 N | 474 | 237 | 2290 N | 764 | 382 | bending of b |
| push | 7770 N | 2590 | 1300 | 12530 N | 4180 | 2090 | pull of b |
| up | free | free | free | free | free | free | not held |
| down | free | free | free | free | free | free | not held |
| side+ | 993 N | 331 | 165 | 1600 N | 534 | 267 | bending of b |
| side- | 993 N | 331 | 166 | 1600 N | 534 | 267 | bending of b |
| bend down | 10.3 N m | 3.42 | 1.71 | 11.6 N m | 3.88 | 1.94 | torsion of b |
| bend up | 10.2 N m | 3.4 | 1.7 | 11.6 N m | 3.85 | 1.93 | torsion of b |
| bend side+ | 15 N m | 4.99 | 2.49 | 24.1 N m | 8.05 | 4.02 | bending of b |
| bend side- | 15 N m | 5.01 | 2.51 | 24.2 N m | 8.08 | 4.04 | bending of b |
| twist+ | 7.05 N m | 2.35 | 1.18 | 8.69 N m | 2.9 | 1.45 | torsion of b |
| twist- | 7.06 N m | 2.35 | 1.18 | 8.69 N m | 2.9 | 1.45 | torsion of b |

Of an uncut bar: pull 8 %, side+ 14 %, bend down 12 %, bend side+ 16 %, twist+ 18 %

## seated-dovetail-splice, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 362 N | 121 | 60.4 | 492 N | 164 | 81.9 | torsion of a |
| push | 12850 N | 4280 | 2140 | 20730 N | 6910 | 3460 | bending of b |
| up | 1610 N | 537 | 268 | 2230 N | 743 | 372 | bending of a |
| down | free | free | free | free | free | free | not held |
| side+ | 345 N | 115 | 57.6 | 416 N | 139 | 69.4 | torsion of a |
| side- | 344 N | 115 | 57.3 | 414 N | 138 | 69.1 | torsion of a |
| bend down | 11.4 N m | 3.79 | 1.9 | 16.7 N m | 5.58 | 2.79 | shear of a |
| bend up | 3.22 N m | 1.07 | 0.537 | 4.24 N m | 1.41 | 0.707 | torsion of a |
| bend side+ | 11.4 N m | 3.8 | 1.9 | 18 N m | 6 | 3 | shear of a |
| bend side- | 11.5 N m | 3.83 | 1.92 | 18.1 N m | 6.04 | 3.02 | shear of a |
| twist+ | 2.76 N m | 0.92 | 0.46 | 2.86 N m | 0.954 | 0.477 | torsion of a |
| twist- | 2.74 N m | 0.915 | 0.457 | 2.85 N m | 0.948 | 0.474 | torsion of a |

Of an uncut bar: pull 2 %, side+ 4 %, bend down 17 %, bend side+ 12 %, twist+ 6 %

## seated-gooseneck-splice, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 609 N | 203 | 102 | 767 N | 256 | 128 | torsion of a |
| push | 12540 N | 4180 | 2090 | 20230 N | 6740 | 3370 | bending of b |
| up | 1290 N | 428 | 214 | 1870 N | 624 | 312 | bending of a |
| down | free | free | free | free | free | free | not held |
| side+ | 449 N | 150 | 74.8 | 536 N | 179 | 89.3 | torsion of a |
| side- | 449 N | 150 | 74.9 | 537 N | 179 | 89.5 | torsion of a |
| bend down | 17.4 N m | 5.81 | 2.9 | 24.3 N m | 8.1 | 4.05 | shear of a |
| bend up | 5.23 N m | 1.74 | 0.871 | 6.36 N m | 2.12 | 1.06 | torsion of a |
| bend side+ | 12.4 N m | 4.12 | 2.06 | 19.9 N m | 6.65 | 3.32 | bending of a |
| bend side- | 12.4 N m | 4.14 | 2.07 | 20 N m | 6.67 | 3.34 | bending of a |
| twist+ | 3.47 N m | 1.16 | 0.578 | 3.59 N m | 1.2 | 0.599 | torsion of a |
| twist- | 3.47 N m | 1.16 | 0.578 | 3.59 N m | 1.2 | 0.599 | torsion of a |

Of an uncut bar: pull 3 %, side+ 5 %, bend down 24 %, bend side+ 13 %, twist+ 8 %

## keyed-tongue-splice, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1090 N | 363 | 182 | 1330 N | 442 | 221 | torsion of a |
| push | 9380 N | 3130 | 1560 | 15130 N | 5040 | 2520 | pull of b |
| up | 704 N | 235 | 117 | 1110 N | 370 | 185 | pull of a |
| down | 1070 N | 357 | 179 | 1500 N | 501 | 250 | bending of a |
| side+ | 868 N | 289 | 145 | 1220 N | 406 | 203 | bending of a |
| side- | 868 N | 289 | 145 | 1220 N | 406 | 203 | bending of a |
| bend down | 10.3 N m | 3.45 | 1.72 | 12.7 N m | 4.23 | 2.11 | PLA: torsion of a; PETG: bending of b |
| bend up | 16.5 N m | 5.52 | 2.76 | 24.1 N m | 8.03 | 4.01 | PLA: bending of a; PETG: torsion of key2, between layers |
| bend side+ | 9.84 N m | 3.28 | 1.64 | 15.7 N m | 5.24 | 2.62 | bending of a |
| bend side- | 9.85 N m | 3.28 | 1.64 | 15.7 N m | 5.24 | 2.62 | bending of a |
| twist+ | 6.46 N m | 2.15 | 1.08 | 6.74 N m | 2.25 | 1.12 | torsion of b |
| twist- | 6.47 N m | 2.16 | 1.08 | 6.75 N m | 2.25 | 1.13 | torsion of b |

Of an uncut bar: pull 4 %, down 22 %, side+ 11 %, bend down 13 %, bend side+ 10 %, twist+ 14 %

## pinned-scarf, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2440 N | 812 | 406 | 3930 N | 1310 | 655 | bending of b |
| push | 16530 N | 5510 | 2750 | 26660 N | 8890 | 4440 | pull of b |
| up | 1070 N | 357 | 178 | 1410 N | 470 | 235 | PLA: shear of pin2; PETG: torsion of b |
| down | 1070 N | 358 | 179 | 1410 N | 469 | 235 | PLA: shear of pin2; PETG: torsion of b |
| side+ | 876 N | 292 | 146 | 1410 N | 471 | 235 | bending of b |
| side- | 1110 N | 369 | 184 | 1780 N | 595 | 297 | bending of b |
| bend down | 38.9 N m | 13 | 6.48 | 61.5 N m | 20.5 | 10.2 | bending of b |
| bend up | 38.9 N m | 13 | 6.48 | 61.5 N m | 20.5 | 10.2 | bending of b |
| bend side+ | 33.6 N m | 11.2 | 5.6 | 54.2 N m | 18.1 | 9.03 | bending of a |
| bend side- | 33.6 N m | 11.2 | 5.6 | 54.2 N m | 18.1 | 9.03 | bending of b |
| twist+ | 18.4 N m | 6.14 | 3.07 | 19.8 N m | 6.58 | 3.29 | torsion of a |
| twist- | 18.4 N m | 6.13 | 3.07 | 19.7 N m | 6.58 | 3.29 | torsion of b |

Of an uncut bar: pull 9 %, down 14 %, side+ 8 %, bend down 27 %, bend side+ 24 %, twist+ 21 %

## keyed-scarf, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2240 N | 748 | 374 | 3620 N | 1210 | 603 | bending of a |
| push | 17700 N | 5900 | 2950 | 28520 N | 9510 | 4750 | pull of b |
| up | 484 N | 161 | 80.6 | 508 N | 169 | 84.7 | shear of b |
| down | 489 N | 163 | 81.5 | 513 N | 171 | 85.5 | shear of a |
| side+ | 527 N | 176 | 87.8 | 652 N | 217 | 109 | torsion of b |
| side- | 997 N | 332 | 166 | 1610 N | 536 | 268 | bending of b |
| bend down | 45.7 N m | 15.2 | 7.61 | 51.4 N m | 17.1 | 8.57 | shear of b |
| bend up | 31.5 N m | 10.5 | 5.25 | 50.8 N m | 16.9 | 8.47 | bending of a |
| bend side+ | 41.7 N m | 13.9 | 6.95 | 65.5 N m | 21.8 | 10.9 | bending of a |
| bend side- | 40.8 N m | 13.6 | 6.8 | 64.2 N m | 21.4 | 10.7 | bending of b |
| twist+ | 24.3 N m | 8.09 | 4.04 | 34.2 N m | 11.4 | 5.7 | PLA: shear of b; PETG: shear of a |
| twist- | 6.79 N m | 2.26 | 1.13 | 8.12 N m | 2.71 | 1.35 | torsion of b |

Of an uncut bar: pull 8 %, down 5 %, side+ 4 %, bend down 23 %, bend side+ 29 %, twist+ 36 %

## butterfly-key, section 40 x 10 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 669 N | 223 | 111 | 1020 N | 341 | 170 | bending of key |
| push | 5010 N | 1670 | 835 | 8080 N | 2690 | 1350 | pull of b |
| up | 445 N | 148 | 74.1 | 700 N | 233 | 117 | bending of b; key must not slide out |
| down | free | free | free | free | free | free | not held |
| side+ | 670 N | 223 | 112 | 861 N | 287 | 143 | PLA: shear of key; PETG: torsion of key |
| side- | 663 N | 221 | 111 | 849 N | 283 | 141 | PLA: shear of key; PETG: torsion of key |
| bend down | 7.3 N m | 2.43 | 1.22 | 11.5 N m | 3.83 | 1.91 | pull of key |
| bend up | 2.99 N m | 0.996 | 0.498 | 4.45 N m | 1.48 | 0.742 | bending of key |
| bend side+ | 15.8 N m | 5.26 | 2.63 | 25.5 N m | 8.49 | 4.25 | bending of key |
| bend side- | 15.8 N m | 5.26 | 2.63 | 25.4 N m | 8.48 | 4.24 | bending of key |
| twist+ | 2.32 N m | 0.772 | 0.386 | 2.42 N m | 0.806 | 0.403 | torsion of key |
| twist- | 2.31 N m | 0.771 | 0.385 | 2.41 N m | 0.804 | 0.402 | torsion of key |

Of an uncut bar: pull 5 %, side+ 11 %, bend down 34 %, bend side+ 19 %, twist+ 12 %

## sliding-dovetail, section 14 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 659 N | 220 | 110 | 1050 N | 351 | 176 | bending of a |
| push | 712 N | 237 | 119 | 1130 N | 376 | 188 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 12.2 N | 4.05 | 2.03 | 19.6 N | 6.53 | 3.27 | bending of a |
| side+ | 593 N | 198 | 98.8 | 956 N | 319 | 159 | bending of a |
| side- | 2720 N | 906 | 453 | 2950 N | 982 | 491 | torsion of a |
| bend down | 10.9 N m | 3.63 | 1.81 | 11.8 N m | 3.92 | 1.96 | torsion of a |
| bend up | 10.9 N m | 3.62 | 1.81 | 12 N m | 4 | 2 | torsion of a |
| bend side+ | 2.07 N m | 0.69 | 0.345 | 3.34 N m | 1.11 | 0.556 | bending of a |
| bend side- | 6.17 N m | 2.06 | 1.03 | 6.76 N m | 2.25 | 1.13 | bending of a |
| twist+ | 13.4 N m | 4.46 | 2.23 | 14 N m | 4.66 | 2.33 | torsion of a |
| twist- | 14.9 N m | 4.98 | 2.49 | 15.7 N m | 5.23 | 2.61 | torsion of b |

Of an uncut bar: pull 4 %, down 0 %, side+ 10 %, bend down 5 %, bend side+ 6 %, twist+ 24 %

## housed-dovetail, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1510 N | 502 | 251 | 2090 N | 698 | 349 | bending of b |
| push | 5080 N | 1690 | 846 | 7450 N | 2480 | 1240 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 2450 N | 817 | 409 | 2610 N | 872 | 436 | torsion of a |
| side+ | 1430 N | 476 | 238 | 1890 N | 628 | 314 | PLA: bending of b; PETG: torsion of b |
| side- | 1430 N | 475 | 238 | 1880 N | 627 | 314 | PLA: bending of b; PETG: torsion of b |
| bend down | 34.2 N m | 11.4 | 5.7 | 43.7 N m | 14.6 | 7.28 | PLA: bending of a; PETG: torsion of a |
| bend up | 18.5 N m | 6.16 | 3.08 | 25.3 N m | 8.44 | 4.22 | torsion of b |
| bend side+ | 24.2 N m | 8.05 | 4.03 | 39 N m | 13 | 6.49 | bending of b |
| bend side- | 24.1 N m | 8.05 | 4.02 | 38.9 N m | 13 | 6.49 | bending of b |
| twist+ | 17.2 N m | 5.74 | 2.87 | 17.4 N m | 5.82 | 2.91 | crushing of a |
| twist- | 17.2 N m | 5.74 | 2.87 | 17.4 N m | 5.82 | 2.91 | crushing of a |

Of an uncut bar: pull 5 %, down 26 %, side+ 11 %, bend down 19 %, bend side+ 17 %, twist+ 19 %

## wedged-tenon, section 12 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 748 N | 249 | 125 | 1210 N | 402 | 201 | bending of wedge |
| push | 6520 N | 2170 | 1090 | 9850 N | 3280 | 1640 | PLA: bending of a; PETG: crushing of a |
| up | 780 N | 260 | 130 | 1260 N | 419 | 210 | bending of b |
| down | 748 N | 249 | 125 | 1210 N | 402 | 201 | bending of b |
| side+ | 604 N | 201 | 101 | 828 N | 276 | 138 | bending of b |
| side- | 604 N | 201 | 101 | 828 N | 276 | 138 | bending of b |
| bend down | 13.4 N m | 4.47 | 2.24 | 21.6 N m | 7.21 | 3.61 | bending of b |
| bend up | 13.8 N m | 4.59 | 2.29 | 22.2 N m | 7.4 | 3.7 | bending of b |
| bend side+ | 10.6 N m | 3.53 | 1.76 | 17.1 N m | 5.69 | 2.85 | bending of b |
| bend side- | 10.6 N m | 3.53 | 1.76 | 17.1 N m | 5.69 | 2.85 | bending of b |
| twist+ | 6.63 N m | 2.21 | 1.11 | 6.87 N m | 2.29 | 1.14 | torsion of b |
| twist- | 6.63 N m | 2.21 | 1.11 | 6.87 N m | 2.29 | 1.14 | torsion of b |

Of an uncut bar: pull 7 %, down 17 %, side+ 21 %, bend down 24 %, bend side+ 47 %, twist+ 35 %

## pinned-tenon, section 12 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 963 N | 321 | 161 | 1060 N | 354 | 177 | PLA: shear of pin; PETG: bending of pin |
| push | 2980 N | 993 | 496 | 4800 N | 1600 | 801 | PLA: bending of a; PETG: crushing of a |
| up | 1560 N | 520 | 260 | 2520 N | 839 | 419 | bending of b |
| down | 1560 N | 520 | 260 | 2520 N | 839 | 419 | bending of b |
| side+ | 979 N | 326 | 163 | 1450 N | 483 | 242 | bending of b |
| side- | 979 N | 326 | 163 | 1450 N | 483 | 242 | bending of b |
| bend down | 28.1 N m | 9.36 | 4.68 | 45.2 N m | 15.1 | 7.54 | bending of b |
| bend up | 28.1 N m | 9.36 | 4.68 | 45.2 N m | 15.1 | 7.54 | bending of b |
| bend side+ | 14.3 N m | 4.75 | 2.38 | 17.3 N m | 5.77 | 2.89 | bending of b |
| bend side- | 14.3 N m | 4.75 | 2.38 | 17.3 N m | 5.77 | 2.89 | bending of b |
| twist+ | 8.46 N m | 2.82 | 1.41 | 8.76 N m | 2.92 | 1.46 | torsion of b |
| twist- | 8.46 N m | 2.82 | 1.41 | 8.76 N m | 2.92 | 1.46 | torsion of b |

Of an uncut bar: pull 6 %, down 36 %, side+ 36 %, bend down 50 %, bend side+ 48 %, twist+ 45 %

## cross-lap, section 20 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 820 N | 273 | 137 | 1120 N | 375 | 187 | PLA: bending of b; PETG: torsion of a |
| push | 888 N | 296 | 148 | 1120 N | 375 | 187 | torsion of a |
| up | free | free | free | free | free | free | not held |
| down | 880 N | 293 | 147 | 1270 N | 423 | 211 | bending of b |
| side+ | 842 N | 281 | 140 | 1060 N | 354 | 177 | torsion of b |
| side- | 842 N | 281 | 140 | 1060 N | 354 | 177 | torsion of b |
| bend down | 7.77 N m | 2.59 | 1.29 | 8.66 N m | 2.89 | 1.44 | PLA: bending of b; PETG: torsion of a |
| bend up | 4.33 N m | 1.44 | 0.722 | 6.99 N m | 2.33 | 1.17 | bending of b |
| bend side+ | 12.1 N m | 4.03 | 2.01 | 19.5 N m | 6.5 | 3.25 | bending of b |
| bend side- | 12.1 N m | 4.03 | 2.01 | 19.5 N m | 6.5 | 3.25 | bending of b |
| twist+ | 4.59 N m | 1.53 | 0.765 | 7.4 N m | 2.47 | 1.23 | bending of a |
| twist- | 7.97 N m | 2.66 | 1.33 | 8.25 N m | 2.75 | 1.38 | torsion of b |

Of an uncut bar: pull 6 %, down 28 %, side+ 14 %, bend down 13 %, bend side+ 29 %, twist+ 27 %

## lattice-lap, section 4 x 12 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 39.6 N | 13.2 | 6.6 | 55.6 N | 18.5 | 9.27 | bending of a |
| push | 54.8 N | 18.3 | 9.13 | 75.8 N | 25.3 | 12.6 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 103 N | 34.4 | 17.2 | 110 N | 36.7 | 18.3 | torsion of b |
| side+ | 105 N | 35.1 | 17.6 | 148 N | 49.4 | 24.7 | bending of b |
| side- | 40.1 N | 13.4 | 6.69 | 60.3 N | 20.1 | 10.1 | bending of a |
| bend down | 0.161 N m | 0.0535 | 0.0268 | 0.213 N m | 0.071 | 0.0355 | PLA: bending of a; PETG: torsion of a |
| bend up | 0.22 N m | 0.0732 | 0.0366 | 0.35 N m | 0.117 | 0.0583 | bending of b |
| bend side+ | 0.178 N m | 0.0593 | 0.0296 | 0.228 N m | 0.076 | 0.038 | PLA: bending of c; PETG: torsion of c |
| bend side- | 0.179 N m | 0.0597 | 0.0298 | 0.258 N m | 0.0859 | 0.043 | bending of a |
| twist+ | 0.118 N m | 0.0395 | 0.0197 | 0.181 N m | 0.0604 | 0.0302 | bending of a |
| twist- | 0.185 N m | 0.0617 | 0.0308 | 0.237 N m | 0.0789 | 0.0395 | PLA: bending of b; PETG: torsion of b |

Of an uncut bar: pull 2 %, down 21 %, side+ 16 %, bend down 4 %, bend side+ 14 %, twist+ 20 %

## box-joint, section 8 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | free | free | free | free | free | free | not held |
| push | 2020 N | 674 | 337 | 2480 N | 828 | 414 | shear of a |
| up | 1330 N | 443 | 222 | 2090 N | 696 | 348 | bending of b |
| down | 1330 N | 443 | 222 | 2090 N | 696 | 348 | bending of b |
| side+ | free | free | free | free | free | free | not held |
| side- | 1500 N | 499 | 250 | 1860 N | 621 | 310 | PLA: bending of b; PETG: shear of b |
| bend down | 4.69 N m | 1.56 | 0.781 | 4.85 N m | 1.62 | 0.809 | torsion of a |
| bend up | 4.69 N m | 1.56 | 0.781 | 4.85 N m | 1.62 | 0.809 | torsion of a |
| bend side+ | free | free | free | free | free | free | not held |
| bend side- | free | free | free | free | free | free | not held |
| twist+ | 4.27 N m | 1.42 | 0.711 | 4.42 N m | 1.47 | 0.736 | torsion of b |
| twist- | 4.27 N m | 1.42 | 0.711 | 4.42 N m | 1.47 | 0.736 | torsion of b |

Of an uncut bar: down 23 %, bend down 2 %, twist+ 22 %

## through-dovetail, section 8 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 454 N | 151 | 75.6 | 724 N | 241 | 121 | bending of a |
| push | 1450 N | 485 | 242 | 1780 N | 592 | 296 | PLA: bending of b; PETG: shear of b |
| up | 1310 N | 437 | 218 | 1900 N | 635 | 317 | bending of b |
| down | 1320 N | 440 | 220 | 1920 N | 639 | 319 | bending of b |
| side+ | 1450 N | 484 | 242 | 1790 N | 597 | 298 | PLA: bending of a; PETG: shear of a |
| side- | free | free | free | free | free | free | not held |
| bend down | 11 N m | 3.67 | 1.83 | 14.9 N m | 4.96 | 2.48 | bending of b |
| bend up | 11.1 N m | 3.69 | 1.85 | 14.8 N m | 4.94 | 2.47 | bending of b |
| bend side+ | 1.61 N m | 0.536 | 0.268 | 2.52 N m | 0.84 | 0.42 | bending of b |
| bend side- | 2.63 N m | 0.878 | 0.439 | 3.95 N m | 1.32 | 0.659 | bending of b |
| twist+ | 3.28 N m | 1.09 | 0.547 | 4.54 N m | 1.51 | 0.756 | PLA: bending of b; PETG: torsion of a |
| twist- | 3.3 N m | 1.1 | 0.55 | 4.54 N m | 1.51 | 0.756 | PLA: bending of b; PETG: torsion of a |

Of an uncut bar: pull 3 %, down 21 %, side+ 33 %, bend down 6 %, bend side+ 8 %, twist+ 23 %

## hidden-dovetail, section 8 x 60 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2090 N | 696 | 348 | 2570 N | 856 | 428 | PLA: bending of b; PETG: shear of b |
| push | 2090 N | 696 | 348 | 2570 N | 856 | 428 | PLA: bending of b; PETG: shear of b |
| up | 2120 N | 707 | 354 | 2820 N | 941 | 470 | shear of b |
| down | 2120 N | 707 | 354 | 2820 N | 941 | 470 | shear of b |
| side+ | 2120 N | 705 | 353 | 2630 N | 875 | 438 | PLA: bending of a; PETG: shear of a |
| side- | free | free | free | free | free | free | not held |
| bend down | 3.91 N m | 1.3 | 0.651 | 4.05 N m | 1.35 | 0.675 | torsion of b |
| bend up | 3.91 N m | 1.3 | 0.651 | 4.05 N m | 1.35 | 0.675 | torsion of b |
| bend side+ | 8.48 N m | 2.83 | 1.41 | 10.1 N m | 3.36 | 1.68 | PLA: shear of b; PETG: crushing of b |
| bend side- | 9.53 N m | 3.18 | 1.59 | 10.1 N m | 3.36 | 1.68 | PLA: shear of b; PETG: crushing of b |
| twist+ | 4.53 N m | 1.51 | 0.756 | 4.7 N m | 1.57 | 0.783 | torsion of a |
| twist- | 4.53 N m | 1.51 | 0.756 | 4.7 N m | 1.57 | 0.783 | torsion of a |

Of an uncut bar: pull 11 %, down 31 %, side+ 49 %, bend down 2 %, bend side+ 32 %, twist+ 24 %

## mitred-lap, section 30 x 12 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 212 N | 70.6 | 35.3 | 278 N | 92.7 | 46.3 | PLA: bending of b; PETG: shear of pin2 |
| push | 2340 N | 781 | 390 | 3520 N | 1170 | 587 | PLA: bending of a; PETG: shear of a |
| up | free | free | free | free | free | free | not held |
| down | 305 N | 102 | 50.8 | 457 N | 152 | 76.2 | bending of b |
| side+ | 342 N | 114 | 57 | 366 N | 122 | 61 | shear of pin2 |
| side- | 406 N | 135 | 67.7 | 496 N | 165 | 82.6 | torsion of b |
| bend down | 2.27 N m | 0.756 | 0.378 | 3.64 N m | 1.21 | 0.606 | bending of pin2 |
| bend up | 1.17 N m | 0.39 | 0.195 | 1.84 N m | 0.613 | 0.306 | bending of pin2 |
| bend side+ | 1.84 N m | 0.614 | 0.307 | 2.38 N m | 0.795 | 0.397 | PLA: bending of b; PETG: torsion of b |
| bend side- | 7.21 N m | 2.4 | 1.2 | 10.1 N m | 3.37 | 1.69 | shear of pin2 |
| twist+ | 1.27 N m | 0.424 | 0.212 | 1.99 N m | 0.664 | 0.332 | bending of pin2 |
| twist- | 0.966 N m | 0.322 | 0.161 | 1.36 N m | 0.453 | 0.226 | PLA: bending of pin2; PETG: shear of pin2 |

Of an uncut bar: pull 2 %, down 11 %, side+ 5 %, bend down 10 %, bend side+ 3 %, twist+ 10 %

## three-way-mitre, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 731 N | 244 | 122 | 757 N | 252 | 126 | bending of a, between layers |
| push | 1430 N | 477 | 239 | 1480 N | 494 | 247 | bending of a, between layers |
| up | free | free | free | free | free | free | not held |
| down | 739 N | 246 | 123 | 765 N | 255 | 127 | torsion of b, between layers |
| side+ | 679 N | 226 | 113 | 703 N | 234 | 117 | torsion of b, between layers |
| side- | 559 N | 186 | 93.1 | 579 N | 193 | 96.4 | torsion of b, between layers |
| bend down | 6.92 N m | 2.31 | 1.15 | 7.17 N m | 2.39 | 1.19 | bending of a, between layers |
| bend up | 7.49 N m | 2.5 | 1.25 | 7.75 N m | 2.58 | 1.29 | bending of b, between layers |
| bend side+ | 6.3 N m | 2.1 | 1.05 | 6.53 N m | 2.18 | 1.09 | torsion of a, between layers |
| bend side- | 6.29 N m | 2.1 | 1.05 | 6.52 N m | 2.17 | 1.09 | torsion of a, between layers |
| twist+ | 6.28 N m | 2.09 | 1.05 | 6.51 N m | 2.17 | 1.08 | torsion of b, between layers |
| twist- | 4.65 N m | 1.55 | 0.775 | 4.82 N m | 1.61 | 0.803 | torsion of c, between layers |

Of an uncut bar: pull 3 %, down 8 %, side+ 7 %, bend down 5 %, bend side+ 5 %, twist+ 7 %
