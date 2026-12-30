# Sources

Dimensions and facts come from these; the drawings are the tool's own. Most pages were read as extracts from a web search, not whole, so check a source before quoting it. The two data sheets were read in full.

| Key in the catalog | Source | Used for |
| --- | --- | --- |
| denmoku-198 | http://www.denmoku-db.jp/files/libs/198/201805091208507764.pdf | Dovetail splice in timber: neck W/4 to W/3, length W/4 to W/2, flare 1/16 to 1/8 of the length |
| denmoku-195 | http://www.denmoku-db.jp/files/libs/195/201803271011323636.pdf | Tabled scarf: depth 1 to length 1.5 to 2, step 15 to 30 mm, pins W/8 to W/6 at a quarter of the length |
| denmoku-194 | http://www.denmoku-db.jp/files/libs/194/201803271011207042.pdf | Scarf with a centre key |
| tenkaizulab-list | https://tenkaizulab.com/column/tsugite-shiguchi-shurui/ | Overview of joints |
| tenkaizulab-okkake | https://tenkaizulab.com/column/okkake-daisen/ | Worked sizes: length 300, width 120, step 15 mm |
| tenkaizulab-kanawa | https://tenkaizulab.com/column/kanawa-tsugi/ | Worked sizes, key 30 mm |
| kirakunat | http://www.kirakunat.com/%E9%87%91%E8%BC%AA%E7%B6%99%E3%81%8E%E3%81%AE%E6%89%8B%E9%A0%86/ | Order of assembly of the keyed scarf |
| rinsan | https://agriknowledge.affrc.go.jp/RN/2030831000.pdf | Load tests of timber splices |
| bigsand | https://www.bigsandwoodworking.com/kama-tsugi-gooseneck-joint/ | Gooseneck: about half the depth over a seat |
| seike | https://www.scribd.com/document/512004181/ | Seike, The Art of Japanese Joinery: the length of the neck hardly changes the strength |
| diy-ie | https://diy-ie.com/ch-tugite.html | Seated splices, slope 1 in 10 |
| diy-ie-18 | https://diy-ie.com/ch-wood-fittings-types.html | Three-way mitre among 18 furniture joints |
| kagu-diy | https://kagu-diy.com/diy/mokkou/setugou | Butterfly key among 58 joints |
| ichimura | https://www.ichimura-seisakusho.co.jp/topics/201803112824/ | Mitred half lap |
| asahi-net, fuchukagu | https://www.asahi-net.or.jp/~tz6y-hrs/furniture03.html , https://fuchukagu.org/news/column/ | Names, which way each opens |
| marusei | https://www.marusei-j.co.jp | Splice with draw keys |
| kyomachiya | http://www.kyomachiya.net/library/yogo/sen.html | Keys and pins |
| sf-terra | http://www.sf-terra.co.jp/interior/mame/other/56/ | Laps and butterfly keys |
| haburikobo-8, -21, -33 | haburikobo.com/knowledge/ k0008.htm, k0021.htm, k0033.htm | Hidden mitred dovetail, sliding dovetail batten, through dovetail |
| kagusi | https://kagusi.com/archives/arikakou.html | Dovetail angle 76 degrees (1 in 4) |
| jaanus-3434 | https://projects.mcah.columbia.edu/jaanus/node/3434 | Hidden mitred dovetail |
| jsa-25-661 | https://www.jstage.jst.go.jp/article/aijt/25/60/25_661/_pdf | Housed dovetail tee |
| takumi | https://takumi.syojin.com/naibu/tsugite-shiguchi/ | Housed dovetail tee |
| shimoyama | https://blog.goo.ne.jp/gooogami/ | Half-dovetail through rail with a wedge |
| green-arch | http://green-arch.or.jp/dentoh/pdf/dentoh_h22_5_3.pdf | Through rails and wedges |
| ibaraki-14 | https://www.itic.pref.ibaraki.jp/publication/doc/research/s60/N14P09.pdf | Lattice: cuts at one and two thirds |
| moritatategu | https://moritatategu.amamin.jp/e13728.html | Three-way lap |
| koubou-yuh | https://koubou-yuh.com/blog/?p=10214 | Three-way mitre |

## Where the defaults leave the wood tradition

Wood splits along the grain, so its joints have long tongues, slender pins and wide shoulders. In printed plastic the prongs of the socket bend open first. The calculator therefore favours a short tongue between thick walls, and keys and pins about a quarter of the width instead of a sixth. Defaults marked `tuned` in `tools/joinery_catalog.py` were found that way; give the wood values as sizes to get the traditional look.

## Printed joints and plastics

- Bambu Lab technical data sheets V3.0, PLA Basic and PETG Basic: links in [strength.md](strength.md).
- Tests of 135 printed PLA joints (C, T and dovetail shapes): https://www.sciencedirect.com/science/article/pii/S2590123026044488 . The best shape reached about 16 % of the solid bar, and a wider neck was weaker: the walls around it became too thin.
- A printed four-sided gooseneck: https://link.springer.com/article/10.1007/s42493-025-00138-w , 0.50 mm of tolerance.
- Shear between layers of printed PLA, 25.74 ± 1.03 MPa: https://www.researchgate.net/publication/366636186
- Small notches in printed PLA cost 1.5 to 8 % of the strength: https://pmc.ncbi.nlm.nih.gov/articles/PMC12787623/
- One movable key with every other part and group fixed is the usual definition of interlocking: Chen et al., Computational Design of High-level Interlocking Puzzles.
