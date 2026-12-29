# What each joint holds at its default size

Written by `bambu-retarget sashimono docs`; change the tools, not this file.

Calculated, not measured: solid walls, parts printed as they lie in the files. Load a print before relying on it.

`breaks`: calculated. `short`: a third of it, for a load of minutes. `lasting`: a sixth, for a load that stays. `free`: only friction holds that motion. For the same shape at k times the size, forces grow with k² and moments with k³; for other proportions run `table`.

## ari-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1000 N | 334 | 167 | 1620 N | 539 | 269 | bending of b |
| push | 10910 N | 3640 | 1820 | 17600 N | 5870 | 2930 | pull of b |
| up | free | free | free | free | free | free | not held |
| down | free | free | free | free | free | free | not held |
| side+ | 1400 N | 466 | 233 | 2250 N | 751 | 375 | bending of b |
| side- | 1400 N | 467 | 234 | 2260 N | 754 | 377 | bending of b |
| bend down | 8.24 N m | 2.75 | 1.37 | 13.3 N m | 4.43 | 2.21 | torsion of b |
| bend up | 8.24 N m | 2.75 | 1.37 | 13.3 N m | 4.43 | 2.21 | torsion of b |
| bend side+ | 10.7 N m | 3.56 | 1.78 | 17.2 N m | 5.74 | 2.87 | bending of b |
| bend side- | 10.7 N m | 3.56 | 1.78 | 17.2 N m | 5.74 | 2.87 | bending of b |
| twist+ | 8.58 N m | 2.86 | 1.43 | 13.8 N m | 4.61 | 2.31 | torsion of a |
| twist- | 8.57 N m | 2.86 | 1.43 | 13.8 N m | 4.61 | 2.3 | torsion of a |

Of an uncut bar: pull 5 %, side+ 20 %, bend down 13 %, bend side+ 11 %, twist+ 17 %

## kama-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1420 N | 474 | 237 | 2290 N | 764 | 382 | bending of b |
| push | 7770 N | 2590 | 1300 | 12530 N | 4180 | 2090 | pull of b |
| up | free | free | free | free | free | free | not held |
| down | free | free | free | free | free | free | not held |
| side+ | 993 N | 331 | 165 | 1600 N | 534 | 267 | bending of b |
| side- | 993 N | 331 | 166 | 1600 N | 534 | 267 | bending of b |
| bend down | 10.7 N m | 3.58 | 1.79 | 17.3 N m | 5.77 | 2.88 | torsion of b |
| bend up | 10.7 N m | 3.55 | 1.78 | 17.2 N m | 5.73 | 2.87 | torsion of b |
| bend side+ | 15 N m | 4.99 | 2.49 | 24.1 N m | 8.05 | 4.02 | bending of b |
| bend side- | 15 N m | 5.01 | 2.51 | 24.2 N m | 8.08 | 4.04 | bending of b |
| twist+ | 7.31 N m | 2.44 | 1.22 | 11.8 N m | 3.93 | 1.96 | torsion of b |
| twist- | 7.31 N m | 2.44 | 1.22 | 11.8 N m | 3.93 | 1.97 | torsion of b |

Of an uncut bar: pull 8 %, side+ 14 %, bend down 17 %, bend side+ 16 %, twist+ 14 %

## koshikake-ari-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 371 N | 124 | 61.8 | 598 N | 199 | 99.6 | torsion of a |
| push | 12850 N | 4280 | 2140 | 20730 N | 6910 | 3460 | bending of b |
| up | 1650 N | 550 | 275 | 2660 N | 886 | 443 | bending of a |
| down | free | free | free | free | free | free | not held |
| side+ | 397 N | 132 | 66.1 | 640 N | 213 | 107 | torsion of a |
| side- | 395 N | 132 | 65.8 | 637 N | 212 | 106 | torsion of a |
| bend down | 11.5 N m | 3.84 | 1.92 | 18.6 N m | 6.19 | 3.09 | shear of a |
| bend up | 3.32 N m | 1.11 | 0.553 | 5.35 N m | 1.78 | 0.892 | torsion of a |
| bend side+ | 11.4 N m | 3.81 | 1.91 | 18.5 N m | 6.15 | 3.08 | shear of a |
| bend side- | 11.5 N m | 3.84 | 1.92 | 18.6 N m | 6.2 | 3.1 | shear of a |
| twist+ | 3.54 N m | 1.18 | 0.59 | 5.71 N m | 1.9 | 0.952 | torsion of a |
| twist- | 3.52 N m | 1.17 | 0.587 | 5.68 N m | 1.89 | 0.947 | torsion of a |

Of an uncut bar: pull 2 %, side+ 6 %, bend down 19 %, bend side+ 12 %, twist+ 7 %

## koshikake-kama-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 657 N | 219 | 110 | 1060 N | 353 | 177 | shear of a |
| push | 12540 N | 4180 | 2090 | 20230 N | 6740 | 3370 | bending of b |
| up | 1300 N | 435 | 217 | 2100 N | 701 | 351 | bending of a |
| down | free | free | free | free | free | free | not held |
| side+ | 515 N | 172 | 85.8 | 830 N | 277 | 138 | torsion of a |
| side- | 516 N | 172 | 85.9 | 832 N | 277 | 139 | torsion of a |
| bend down | 18.2 N m | 6.05 | 3.03 | 29.3 N m | 9.76 | 4.88 | shear of a |
| bend up | 5.71 N m | 1.9 | 0.952 | 9.21 N m | 3.07 | 1.54 | torsion of a |
| bend side+ | 12.4 N m | 4.12 | 2.06 | 19.9 N m | 6.65 | 3.32 | bending of a |
| bend side- | 12.4 N m | 4.14 | 2.07 | 20 N m | 6.67 | 3.34 | bending of a |
| twist+ | 4.41 N m | 1.47 | 0.735 | 7.12 N m | 2.37 | 1.19 | torsion of a |
| twist- | 4.42 N m | 1.47 | 0.737 | 7.13 N m | 2.38 | 1.19 | torsion of a |

Of an uncut bar: pull 4 %, side+ 7 %, bend down 29 %, bend side+ 13 %, twist+ 9 %

## sao-shachi-tsugi, section 30 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1180 N | 392 | 196 | 1900 N | 632 | 316 | shear of a |
| push | 9380 N | 3130 | 1560 | 15130 N | 5040 | 2520 | pull of b |
| up | 706 N | 235 | 118 | 1140 N | 380 | 190 | pull of a |
| down | 1090 N | 365 | 182 | 1770 N | 589 | 294 | bending of a |
| side+ | 899 N | 300 | 150 | 1450 N | 483 | 242 | bending of a |
| side- | 899 N | 300 | 150 | 1450 N | 483 | 242 | bending of a |
| bend down | 11.1 N m | 3.69 | 1.85 | 17.9 N m | 5.96 | 2.98 | torsion of a |
| bend up | 17.4 N m | 5.8 | 2.9 | 24.4 N m | 8.14 | 4.07 | PLA: bending of a; PETG: torsion of key2, between layers |
| bend side+ | 9.86 N m | 3.29 | 1.64 | 15.9 N m | 5.3 | 2.65 | bending of a |
| bend side- | 9.87 N m | 3.29 | 1.64 | 15.9 N m | 5.31 | 2.65 | bending of a |
| twist+ | 11.1 N m | 3.71 | 1.85 | 17.7 N m | 5.89 | 2.94 | PLA: torsion of a; PETG: crushing of b |
| twist- | 9.61 N m | 3.2 | 1.6 | 15.5 N m | 5.17 | 2.58 | torsion of a |

Of an uncut bar: pull 6 %, down 15 %, side+ 13 %, bend down 18 %, bend side+ 11 %, twist+ 21 %

## okkake-daisen-tsugi, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2440 N | 812 | 406 | 3930 N | 1310 | 655 | bending of b |
| push | 16530 N | 5510 | 2750 | 26660 N | 8890 | 4440 | pull of b |
| up | 1070 N | 358 | 179 | 1730 N | 577 | 288 | shear of pin2 |
| down | 1070 N | 358 | 179 | 1730 N | 578 | 289 | shear of pin2 |
| side+ | 876 N | 292 | 146 | 1410 N | 471 | 235 | bending of b |
| side- | 1110 N | 369 | 184 | 1780 N | 595 | 297 | bending of b |
| bend down | 39.3 N m | 13.1 | 6.55 | 63.4 N m | 21.1 | 10.6 | bending of b |
| bend up | 39.3 N m | 13.1 | 6.55 | 63.4 N m | 21.1 | 10.6 | bending of b |
| bend side+ | 33.6 N m | 11.2 | 5.6 | 54.2 N m | 18.1 | 9.03 | bending of a |
| bend side- | 33.6 N m | 11.2 | 5.6 | 54.2 N m | 18.1 | 9.03 | bending of b |
| twist+ | 21.9 N m | 7.3 | 3.65 | 35.3 N m | 11.8 | 5.88 | torsion of a |
| twist- | 21.9 N m | 7.3 | 3.65 | 35.3 N m | 11.8 | 5.89 | torsion of b |

Of an uncut bar: pull 9 %, down 10 %, side+ 8 %, bend down 28 %, bend side+ 24 %, twist+ 22 %

## kanawa-tsugi, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2240 N | 748 | 374 | 3620 N | 1210 | 603 | bending of a |
| push | 17710 N | 5900 | 2950 | 28560 N | 9520 | 4760 | pull of b |
| up | 504 N | 168 | 84 | 813 N | 271 | 136 | shear of b |
| down | 509 N | 170 | 84.9 | 822 N | 274 | 137 | shear of a |
| side+ | 520 N | 173 | 86.6 | 838 N | 279 | 140 | torsion of b |
| side- | 997 N | 332 | 166 | 1610 N | 536 | 268 | bending of b |
| bend down | 47 N m | 15.7 | 7.83 | 75.8 N m | 25.3 | 12.6 | shear of b |
| bend up | 31.5 N m | 10.5 | 5.25 | 50.8 N m | 16.9 | 8.47 | bending of a |
| bend side+ | 41.8 N m | 13.9 | 6.97 | 67.4 N m | 22.5 | 11.2 | bending of a |
| bend side- | 40.9 N m | 13.6 | 6.81 | 65.9 N m | 22 | 11 | bending of b |
| twist+ | 24.1 N m | 8.04 | 4.02 | 38.9 N m | 13 | 6.48 | shear of b |
| twist- | 6.69 N m | 2.23 | 1.11 | 10.8 N m | 3.6 | 1.8 | torsion of b |

Of an uncut bar: pull 8 %, down 5 %, side+ 5 %, bend down 34 %, bend side+ 30 %, twist+ 24 %

## chigiri, section 40 x 10 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 672 N | 224 | 112 | 1080 N | 361 | 181 | bending of key |
| push | 5010 N | 1670 | 835 | 8080 N | 2690 | 1350 | pull of b |
| up | 446 N | 149 | 74.4 | 720 N | 240 | 120 | bending of b; key must not slide out |
| down | free | free | free | free | free | free | not held |
| side+ | 688 N | 229 | 115 | 1100 N | 367 | 184 | shear of key |
| side- | 681 N | 227 | 113 | 1100 N | 366 | 183 | shear of key |
| bend down | 7.34 N m | 2.45 | 1.22 | 11.8 N m | 3.95 | 1.97 | pull of key |
| bend up | 3.01 N m | 1 | 0.502 | 4.85 N m | 1.62 | 0.809 | bending of key |
| bend side+ | 15.8 N m | 5.26 | 2.63 | 25.5 N m | 8.49 | 4.25 | bending of key |
| bend side- | 15.8 N m | 5.26 | 2.63 | 25.4 N m | 8.48 | 4.24 | bending of key |
| twist+ | 2.47 N m | 0.822 | 0.411 | 3.98 N m | 1.33 | 0.663 | torsion of key |
| twist- | 2.46 N m | 0.821 | 0.41 | 3.97 N m | 1.32 | 0.662 | torsion of key |

Of an uncut bar: pull 5 %, side+ 14 %, bend down 36 %, bend side+ 19 %, twist+ 12 %

## suitsuki-zan, section 60 x 14 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 660 N | 220 | 110 | 1060 N | 355 | 177 | bending of a |
| push | 713 N | 238 | 119 | 1150 N | 383 | 192 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 12.2 N | 4.06 | 2.03 | 19.6 N | 6.54 | 3.27 | bending of a |
| side+ | 593 N | 198 | 98.8 | 956 N | 319 | 159 | bending of a |
| side- | 3240 N | 1080 | 540 | 3360 N | 1120 | 560 | bending of b, between layers |
| bend down | 12.1 N m | 4.04 | 2.02 | 19.5 N m | 6.51 | 3.26 | torsion of a |
| bend up | 12 N m | 4.01 | 2 | 19.4 N m | 6.46 | 3.23 | torsion of a |
| bend side+ | 2.07 N m | 0.69 | 0.345 | 3.34 N m | 1.11 | 0.556 | bending of a |
| bend side- | 6.43 N m | 2.14 | 1.07 | 10.4 N m | 3.46 | 1.73 | bending of a |
| twist+ | 17 N m | 5.67 | 2.84 | 21.8 N m | 7.27 | 3.64 | PLA: torsion of b; PETG: torsion of b, between layers |
| twist- | 19.4 N m | 6.46 | 3.23 | 21.8 N m | 7.27 | 3.64 | PLA: torsion of b; PETG: torsion of b, between layers |

Of an uncut bar: pull 4 %, down 0 %, side+ 10 %, bend down 34 %, bend side+ 1 %, twist+ 38 %

## oire-ari-kake, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1550 N | 516 | 258 | 2500 N | 832 | 416 | bending of b |
| push | 5400 N | 1800 | 901 | 8720 N | 2910 | 1450 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 3370 N | 1120 | 562 | 5440 N | 1810 | 907 | torsion of a |
| side+ | 1500 N | 499 | 250 | 2420 N | 806 | 403 | bending of b |
| side- | 1500 N | 499 | 249 | 2410 N | 805 | 402 | bending of b |
| bend down | 40.3 N m | 13.4 | 6.72 | 65.1 N m | 21.7 | 10.8 | bending of a |
| bend up | 19.1 N m | 6.37 | 3.18 | 30.8 N m | 10.3 | 5.13 | torsion of b |
| bend side+ | 24.2 N m | 8.05 | 4.03 | 39 N m | 13 | 6.5 | bending of b |
| bend side- | 24.1 N m | 8.05 | 4.02 | 38.9 N m | 13 | 6.49 | bending of b |
| twist+ | 18.3 N m | 6.11 | 3.06 | 29.6 N m | 9.86 | 4.93 | torsion of b |
| twist- | 18.3 N m | 6.09 | 3.05 | 29.5 N m | 9.83 | 4.91 | torsion of b |

Of an uncut bar: pull 6 %, down 31 %, side+ 14 %, bend down 29 %, bend side+ 17 %, twist+ 18 %

## sage-kama, section 12 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 749 N | 250 | 125 | 1210 N | 402 | 201 | bending of wedge |
| push | 6530 N | 2180 | 1090 | 9850 N | 3280 | 1640 | PLA: bending of a; PETG: crushing of a |
| up | 780 N | 260 | 130 | 1260 N | 419 | 210 | bending of b |
| down | 748 N | 249 | 125 | 1210 N | 402 | 201 | bending of b |
| side+ | 624 N | 208 | 104 | 1010 N | 336 | 168 | bending of b |
| side- | 624 N | 208 | 104 | 1010 N | 336 | 168 | bending of b |
| bend down | 13.4 N m | 4.47 | 2.24 | 21.6 N m | 7.21 | 3.61 | bending of b |
| bend up | 13.8 N m | 4.59 | 2.29 | 22.2 N m | 7.4 | 3.7 | bending of b |
| bend side+ | 10.6 N m | 3.53 | 1.76 | 17.1 N m | 5.69 | 2.85 | bending of b |
| bend side- | 10.6 N m | 3.53 | 1.76 | 17.1 N m | 5.69 | 2.85 | bending of b |
| twist+ | 8.12 N m | 2.71 | 1.35 | 13.1 N m | 4.36 | 2.18 | torsion of b |
| twist- | 8.12 N m | 2.71 | 1.35 | 13.1 N m | 4.36 | 2.18 | torsion of b |

Of an uncut bar: pull 7 %, down 17 %, side+ 15 %, bend down 24 %, bend side+ 47 %, twist+ 39 %

## komisen-hozo, section 12 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 1070 N | 355 | 178 | 1520 N | 507 | 254 | PLA: shear of pin; PETG: crushing of a |
| push | 6020 N | 2010 | 1000 | 8290 N | 2760 | 1380 | PLA: bending of a; PETG: crushing of a |
| up | 1560 N | 521 | 260 | 2520 N | 840 | 420 | bending of b |
| down | 1560 N | 521 | 260 | 2520 N | 840 | 420 | bending of b |
| side+ | 990 N | 330 | 165 | 1600 N | 533 | 266 | bending of b |
| side- | 990 N | 330 | 165 | 1600 N | 533 | 266 | bending of b |
| bend down | 28.1 N m | 9.38 | 4.69 | 45.4 N m | 15.1 | 7.57 | bending of b |
| bend up | 28.1 N m | 9.38 | 4.69 | 45.4 N m | 15.1 | 7.57 | bending of b |
| bend side+ | 14.9 N m | 4.95 | 2.48 | 23.6 N m | 7.86 | 3.93 | PLA: bending of b; PETG: crushing of a |
| bend side- | 14.9 N m | 4.95 | 2.48 | 23.6 N m | 7.86 | 3.93 | PLA: bending of b; PETG: crushing of a |
| twist+ | 13.4 N m | 4.48 | 2.24 | 21.7 N m | 7.22 | 3.61 | torsion of b |
| twist- | 13.4 N m | 4.48 | 2.24 | 21.7 N m | 7.22 | 3.61 | torsion of b |

Of an uncut bar: pull 8 %, down 36 %, side+ 23 %, bend down 50 %, bend side+ 66 %, twist+ 65 %

## ai-gaki, section 20 x 20 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 820 N | 273 | 137 | 1320 N | 441 | 220 | bending of b |
| push | 927 N | 309 | 154 | 1490 N | 498 | 249 | torsion of a |
| up | free | free | free | free | free | free | not held |
| down | 895 N | 298 | 149 | 1440 N | 481 | 241 | bending of b |
| side+ | 879 N | 293 | 146 | 1420 N | 472 | 236 | torsion of b |
| side- | 871 N | 290 | 145 | 1400 N | 468 | 234 | bending of a |
| bend down | 7.77 N m | 2.59 | 1.29 | 12.5 N m | 4.18 | 2.09 | bending of b |
| bend up | 4.33 N m | 1.44 | 0.722 | 6.99 N m | 2.33 | 1.17 | bending of b |
| bend side+ | 12.1 N m | 4.03 | 2.01 | 19.5 N m | 6.5 | 3.25 | bending of b |
| bend side- | 12.1 N m | 4.03 | 2.01 | 19.5 N m | 6.5 | 3.25 | bending of b |
| twist+ | 4.59 N m | 1.53 | 0.765 | 7.4 N m | 2.47 | 1.23 | bending of a |
| twist- | 8.26 N m | 2.75 | 1.38 | 13.3 N m | 4.44 | 2.22 | bending of a |

Of an uncut bar: pull 7 %, down 19 %, side+ 18 %, bend down 19 %, bend side+ 29 %, twist+ 15 %

## mitsu-kude, section 4 x 12 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 42.1 N | 14 | 7.02 | 68 N | 22.7 | 11.3 | bending of a |
| push | 59 N | 19.7 | 9.83 | 95.1 N | 31.7 | 15.9 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 113 N | 37.7 | 18.8 | 182 N | 60.7 | 30.4 | bending of a |
| side+ | 115 N | 38.3 | 19.2 | 185 N | 61.8 | 30.9 | bending of b |
| side- | 41.3 N | 13.8 | 6.88 | 66.6 N | 22.2 | 11.1 | bending of a |
| bend down | 0.176 N m | 0.0587 | 0.0294 | 0.284 N m | 0.0947 | 0.0474 | bending of a |
| bend up | 0.221 N m | 0.0735 | 0.0368 | 0.356 N m | 0.119 | 0.0593 | bending of b |
| bend side+ | 0.193 N m | 0.0643 | 0.0322 | 0.311 N m | 0.104 | 0.0519 | bending of c |
| bend side- | 0.188 N m | 0.0628 | 0.0314 | 0.304 N m | 0.101 | 0.0506 | bending of a |
| twist+ | 0.121 N m | 0.0402 | 0.0201 | 0.195 N m | 0.0649 | 0.0324 | bending of a |
| twist- | 0.202 N m | 0.0672 | 0.0336 | 0.325 N m | 0.108 | 0.0542 | bending of b |

Of an uncut bar: pull 3 %, down 20 %, side+ 20 %, bend down 6 %, bend side+ 19 %, twist+ 13 %

## ishidatami-gumi, section 60 x 8 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | free | free | free | free | free | free | not held |
| push | 2120 N | 708 | 354 | 3430 N | 1140 | 571 | bending of a |
| up | 1340 N | 447 | 223 | 2160 N | 721 | 360 | bending of b |
| down | 1340 N | 447 | 223 | 2160 N | 721 | 360 | bending of b |
| side+ | free | free | free | free | free | free | not held |
| side- | 1570 N | 523 | 262 | 2530 N | 844 | 422 | bending of b |
| bend down | 5.17 N m | 1.72 | 0.862 | 8.34 N m | 2.78 | 1.39 | bending of a |
| bend up | 5.17 N m | 1.72 | 0.862 | 8.34 N m | 2.78 | 1.39 | bending of a |
| bend side+ | free | free | free | free | free | free | not held |
| bend side- | free | free | free | free | free | free | not held |
| twist+ | 5.19 N m | 1.73 | 0.865 | 8.37 N m | 2.79 | 1.4 | torsion of b |
| twist- | 5.19 N m | 1.73 | 0.865 | 8.37 N m | 2.79 | 1.4 | torsion of b |

Of an uncut bar: down 23 %, bend down 26 %, twist+ 24 %

## ari-gumi, section 60 x 8 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 456 N | 152 | 76 | 736 N | 245 | 123 | bending of a |
| push | 1550 N | 516 | 258 | 2500 N | 833 | 416 | bending of b |
| up | 1350 N | 451 | 226 | 2180 N | 727 | 364 | bending of b |
| down | 1360 N | 455 | 227 | 2200 N | 733 | 367 | bending of b |
| side+ | 1520 N | 508 | 254 | 2460 N | 820 | 410 | bending of a |
| side- | free | free | free | free | free | free | not held |
| bend down | 11.4 N m | 3.82 | 1.91 | 18.5 N m | 6.16 | 3.08 | bending of a |
| bend up | 11.5 N m | 3.82 | 1.91 | 18.5 N m | 6.16 | 3.08 | bending of a |
| bend side+ | 1.62 N m | 0.541 | 0.27 | 2.62 N m | 0.872 | 0.436 | bending of b |
| bend side- | 2.7 N m | 0.901 | 0.451 | 4.36 N m | 1.45 | 0.727 | bending of b |
| twist+ | 3.5 N m | 1.17 | 0.583 | 5.64 N m | 1.88 | 0.94 | bending of b |
| twist- | 3.55 N m | 1.18 | 0.592 | 5.73 N m | 1.91 | 0.955 | bending of b |

Of an uncut bar: pull 3 %, down 24 %, side+ 27 %, bend down 58 %, bend side+ 1 %, twist+ 16 %

## kakushi-ari, section 60 x 8 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 2200 N | 734 | 367 | 3260 N | 1090 | 544 | PLA: bending of b; PETG: crushing of b |
| push | 2200 N | 734 | 367 | 3550 N | 1180 | 592 | bending of b |
| up | 2780 N | 926 | 463 | 4480 N | 1490 | 747 | shear of b |
| down | 2780 N | 926 | 463 | 4480 N | 1490 | 747 | shear of b |
| side+ | 2230 N | 744 | 372 | 3600 N | 1200 | 600 | bending of a |
| side- | free | free | free | free | free | free | not held |
| bend down | 11.9 N m | 3.96 | 1.98 | 19.2 N m | 6.39 | 3.2 | torsion of b |
| bend up | 11.9 N m | 3.96 | 1.98 | 19.2 N m | 6.39 | 3.2 | torsion of b |
| bend side+ | 8.92 N m | 2.97 | 1.49 | 10.1 N m | 3.36 | 1.68 | PLA: bending of b; PETG: crushing of b |
| bend side- | 9.95 N m | 3.32 | 1.66 | 10.1 N m | 3.36 | 1.68 | crushing of b |
| twist+ | 9.64 N m | 3.21 | 1.61 | 14.4 N m | 4.8 | 2.4 | PLA: shear of b; PETG: crushing of b |
| twist- | 9.64 N m | 3.21 | 1.61 | 14.4 N m | 4.8 | 2.4 | PLA: shear of b; PETG: crushing of b |

Of an uncut bar: pull 14 %, down 49 %, side+ 39 %, bend down 60 %, bend side+ 4 %, twist+ 42 %

## tome-aikaki, section 30 x 12 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 295 N | 98.3 | 49.2 | 476 N | 159 | 79.3 | shear of pin2 |
| push | 2580 N | 860 | 430 | 4160 N | 1390 | 694 | bending of a |
| up | free | free | free | free | free | free | not held |
| down | 314 N | 105 | 52.3 | 506 N | 169 | 84.4 | bending of b |
| side+ | 377 N | 126 | 62.8 | 608 N | 203 | 101 | shear of pin2 |
| side- | 570 N | 190 | 95 | 919 N | 306 | 153 | shear of pin2 |
| bend down | 2.27 N m | 0.757 | 0.378 | 3.66 N m | 1.22 | 0.61 | bending of pin2 |
| bend up | 1.17 N m | 0.391 | 0.196 | 1.89 N m | 0.631 | 0.315 | bending of pin2 |
| bend side+ | 4.31 N m | 1.44 | 0.718 | 6.95 N m | 2.32 | 1.16 | bending of b |
| bend side- | 7.47 N m | 2.49 | 1.25 | 12.1 N m | 4.02 | 2.01 | shear of pin2 |
| twist+ | 1.28 N m | 0.426 | 0.213 | 2.06 N m | 0.687 | 0.344 | bending of pin2 |
| twist- | 0.969 N m | 0.323 | 0.161 | 1.56 N m | 0.521 | 0.26 | bending of pin2 |

Of an uncut bar: pull 3 %, down 7 %, side+ 9 %, bend down 10 %, bend side+ 8 %, twist+ 6 %

## sanpo-dome, section 30 x 30 mm

| Load | PLA Basic: breaks | short | lasting | PETG Basic: breaks | short | lasting | gives way first |
|---|---|---|---|---|---|---|---|
| pull | 746 N | 249 | 124 | 773 N | 258 | 129 | bending of a, between layers |
| push | 1470 N | 488 | 244 | 1520 N | 506 | 253 | bending of a, between layers |
| up | free | free | free | free | free | free | not held |
| down | 1160 N | 388 | 194 | 1210 N | 402 | 201 | bending of b, between layers |
| side+ | 1150 N | 384 | 192 | 1190 N | 397 | 199 | shear of a, between layers |
| side- | 1180 N | 392 | 196 | 1210 N | 402 | 201 | PLA: shear of a, between layers; PETG: crushing of b |
| bend down | 6.95 N m | 2.32 | 1.16 | 7.2 N m | 2.4 | 1.2 | bending of a, between layers |
| bend up | 8.75 N m | 2.92 | 1.46 | 9.06 N m | 3.02 | 1.51 | bending of a, between layers |
| bend side+ | 7.05 N m | 2.35 | 1.18 | 7.31 N m | 2.44 | 1.22 | torsion of a, between layers |
| bend side- | 7.04 N m | 2.35 | 1.17 | 7.29 N m | 2.43 | 1.21 | torsion of a, between layers |
| twist+ | 8.39 N m | 2.8 | 1.4 | 8.69 N m | 2.9 | 1.45 | bending of a, between layers |
| twist- | 5.32 N m | 1.77 | 0.887 | 5.51 N m | 1.84 | 0.919 | bending of a, between layers |

Of an uncut bar: pull 3 %, down 12 %, side+ 12 %, bend down 6 %, bend side+ 6 %, twist+ 9 %
