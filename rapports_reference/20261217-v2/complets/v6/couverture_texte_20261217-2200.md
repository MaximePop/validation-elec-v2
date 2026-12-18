# V6 · Couverture texte XML (citeStructure) et HTML rendu (XSL) — 17/12/2026 22:00

API `http://localhost:8081/api/dts` · n-grammes exacts de 5 mots entiers · lacune = 8+ mots consécutifs absents.

| Corpus | Ressource | Verdict | Mode dots-vue | Mots TEI | Couv. XML | Couv. HTML rendu | Lacunes HTML (mots) | Perte XSL estimée |
|---|---|---|---|---:|---:|---:|---:|---:|
| cartulaires | CGPA-RE | ⚠️ (tronqué) | editByCiteType(partie,acte,notice) | 195379 | 100.00 % | 99.01 % | 5 (54 m.) | 54 m. |
| cartulaires | NDMV-AB | ⚠️ (tronqué) | editByCiteType(partie,acte,notice) | 40760 | 100.00 % | 99.68 % | 1 (11 m.) | 11 m. |
| cartulaires | SGPA-AB | ⚠️ (tronqué) | editByCiteType(partie,acte,notice) | 62056 | 100.00 % | 98.33 % | 5 (45 m.) | 45 m. |
| cartulaires | cartulaire-blanc | ✅ | editByCiteType(partie,acte,notice) | 6283 | 100.00 % | 100.00 % | 0 (0 m.) | 0 m. |
| christofle | christofle_1437 | ⚠️ (tronqué) | editByCiteType(Section,Note,lettre,indexLieuxPersonnes,indexTypesActes) | 97823 | 100.00 % | 99.98 % | 0 (0 m.) | 0 m. |
| chroniqueslatines | chroniqueslatines_edition | ⚠️ (tronqué) | editByCiteType(section,chapitre) | 56543 | 99.77 % | 96.66 % | 12 (183 m.) | 183 m. |
| cid | cid1983 | ✗ | editByCiteType(article) | 263159 | 99.99 % | 99.32 % | 26 (290 m.) | 277 m. |
| cid | cid1990 | ✗ | editByCiteType(article) | 59640 | 99.97 % | 99.53 % | 1 (10 m.) | 0 m. |
| cid | cid1993 | ✗ | editByCiteType(article) | 253471 | 99.96 % | 99.19 % | 15 (235 m.) | 131 m. |
| cid | cid1998 | ✗ | editByCiteType(article) | 212181 | 99.98 % | 99.33 % | 13 (193 m.) | 153 m. |
| cjc | anonyme_LJP_introduction | ✅ | editByLevel(1) [AUCUN MATCH editByCiteType!] | 1200 | 0.00 % | 100.00 % | 0 (0 m.) | 0 m. |
| cjc | anonyme_LJP_l12_BNF_fr-2844 | ✅ | editByCiteType(partie,part,section) | 18056 | 99.84 % | 99.00 % | 0 (0 m.) | 0 m. |
| cjc | justinien_authenticum_notice | ✗ | editByCiteType(partie,part,section) | 64732 | 100.00 % | 98.69 % | 6 (63 m.) | 63 m. |
| cjc | justinien_codi_l7_BNF_fr_1933 | ✅ | editByCiteType(partie,part,section) | 13681 | 100.00 % | 99.64 % | 0 (0 m.) | 0 m. |
| dubourg | dubourg_correspondance | ⚠️ (tronqué) | editByCiteType(lettre,index) | 32030 | 98.28 % | 99.74 % | 0 (0 m.) | 0 m. |
| ducange | ducange_A | ⚠️ (tronqué) | editByCiteType(vedette,entry) | 596610 | 3.44 % | 99.96 % | 0 (0 m.) | 0 m. |
| ducange | ducange_N | ⚠️ (tronqué) | editByCiteType(vedette,entry) | 82094 | 7.91 % | 99.92 % | 0 (0 m.) | 0 m. |
| ducange | ducange_auctorum | ✅ | editByLevel(1) [AUCUN MATCH editByCiteType!] | 64000 | 100.00 % | 100.00 % | 0 (0 m.) | 0 m. |
| ducange | ducange_glossaire_M | ⚠️ (tronqué) | editByCiteType(vedette,entry) | 18471 | 6.91 % | 100.00 % | 0 (0 m.) | 0 m. |
| editsdepacification | edits | ✗ | editByCiteType(part,edit,index) | 87156 | 99.89 % | 99.79 % | 1 (9 m.) | 0 m. |
| interpares2 | interpares2-edition | ✅ | editByCiteType(page,div) | 180998 | 99.95 % | 99.92 % | 0 (0 m.) | 0 m. |
| montferrand | montferrand-comptes | ✗ | editByCiteType(partie,compte,index) | 73039 | 99.72 % | 76.84 % | 30 (15765 m.) | 15558 m. |
| morchesne | morchesne-edition | ⚠️ (tronqué) | editByCiteType(partie,formulaire) | 143083 | 99.80 % | 99.55 % | 0 (0 m.) | 0 m. |
| obituairestmont | obituairestmont-edition | ⚠️ (tronqué) | editByCiteType(partie,mensis,calendrier,abreviation,gloss,biblio) | 74161 | 81.74 % | 98.86 % | 4 (34 m.) | 34 m. |
| saintgermaindespres | saintgermain | ⚠️ (tronqué) | editByCiteType(piece,section) | 106989 | 100.00 % | 100.00 % | 0 (0 m.) | 0 m. |
| sanctoral | sanctoral-edition | ⚠️ (tronqué) | editByCiteType(section,dies) | 115399 | 100.00 % | 99.07 % | 2 (20 m.) | 20 m. |

## Détail des lacunes HTML (XSL ou citeStructure)

### cartulaires — CGPA-RE (editByCiteType(partie,acte,notice), XML 100.00 % → HTML 99.01 %)

- **16 mots** (pos 13996) : « var de omnibus villis parisiaci agros vel terraturiis var terratoria territoria habere videntur concessas var concessa »
- **9 mots** (pos 14163) : « var deum timentibus hominibus additum vel conlatum var collatum »
- **8 mots** (pos 14220) : « var omnibus reddibutionibus quibuslibet absque ullius var illius »
- **10 mots** (pos 15380) : « var tertio quae dicitur var qui vocatur molinis var mulinis »
- **11 mots** (pos 15873) : « var stephani comitis et amaltrudis conjuge var conjugi conjugis ejus comitissa »

### cartulaires — NDMV-AB (editByCiteType(partie,acte,notice), XML 100.00 % → HTML 99.68 %)

- **11 mots** (pos 3907) : « louis xi consule ambianensi karolo charles comte amiens feliciter amen __SEP__ »

### cartulaires — SGPA-AB (editByCiteType(partie,acte,notice), XML 100.00 % → HTML 98.33 %)

- **8 mots** (pos 1793) : « halphen comté anjou et celui henri er in »
- **12 mots** (pos 5252) : « sic pour widonis waleranni filii nostri camerii sic pour camerarii actum publice »
- **8 mots** (pos 9902) : « ego hubaldus presbyter cardinalis suivi de anastasiæ barré »
- **9 mots** (pos 11187) : « suivi de domini exponctué fundamentum domini stat ii tim »
- **8 mots** (pos 24683) : « dei gratia tituli sancti sancti porté en interligne »

### chroniqueslatines — chroniqueslatines_edition (editByCiteType(section,chapitre), XML 99.77 % → HTML 96.66 %)

- **8 mots** (pos 2000) : « préface cicero de officiis iii cicero pro sestio »
- **9 mots** (pos 2016) : « ii orosius historiarum adversum paganos préface préface iii préface »
- **16 mots** (pos 2040) : « préface iv préface iv préface iv préface sallustius bellum jugurthinum cxiv préface terentius heautontimorumenos praef lettre »
- **44 mots** (pos 2061) : « virgilius aeneis vi prologue ii ii vi iii iv iii bible act apost iii cor ii eccli ii ii ezech iii gen iii hebr iii jn iii job xxix iii mach mat vii ii iii is ii rom prologue thes ii par iii prov »
- **8 mots** (pos 2218) : « ii xii ed krusch iii xxi ed krusch »
- **9 mots** (pos 2533) : « gesta theodorici regis ii ii ii gregorius magnus dialogi »
- **39 mots** (pos 2997) : « lv ii lv ii lv ii lv ii ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii lx ii »
- **8 mots** (pos 3244) : « xvi ii xvi ii xvi ii xv ii »
- **11 mots** (pos 20149) : « francam franci am tantum ac la tinam noverat linguam sira syra »
- **10 mots** (pos 21000) : « uxore ac filiis libertate libertati libertati premioque terre donatus est »

### cid — cid1983 (editByCiteType(article), XML 99.99 % → HTML 99.32 %)

- **8 mots** (pos 19257) : « ziegler wie oben anm die hofrechnung von geldern »
- **9 mots** (pos 65483) : « und genoerius vgl oben anm die untitulierten schreiber pontius »
- **9 mots** (pos 67172) : « rodovuinus presbyter roth nr wie hievor zweimal bernardus diaconus »
- **9 mots** (pos 99812) : « mag gottfried mai luntz watzl benzo otto von mödling »
- **10 mots** (pos 166377) : « per venire al redlich redlich urkundenlehre einleitung berlin allo steinacker »
- **10 mots** (pos 202091) : « ibidem documentos de donados paniaguados ibidem documentos de censales ibidem »
- **14 mots** (pos 202115) : « ibidem documentos de permuta ibidem documentos de testamento ibidem documentos de convenio acuerdo ibidem »
- **11 mots** (pos 202197) : « de collazos ibidem xv xvii de compraventa ibidem xx xxi permutas »
- **19 mots** (pos 210149) : « ibidem leg núm una prenda ibidem leg núm una devolución perg xiv carp una promesa ibidem perg xiv carp »
- **18 mots** (pos 210793) : « en un testamento ibidem leg núm una conveniencia ibidem leg núm una carta de baiulia ibidem leg núm »

### cid — cid1990 (editByCiteType(article), XML 99.97 % → HTML 99.53 %)

- **10 mots** (pos 24837) : « privilège faux ibidem collection manuscrits nr écrits hors la loi »

### cid — cid1993 (editByCiteType(article), XML 99.96 % → HTML 99.19 %)

- **15 mots** (pos 9098) : « augsburg feist helleiner wie anm mainz hein wie anm und soissons gallia christiana instrumenta nr »
- **11 mots** (pos 9244) : « schöffel wie anm basel gössi wie anm oder auch in mailand »
- **18 mots** (pos 12423) : « zu merseburg zöllner wie anm nr in der diözese basel gössi wie anm nr in naumburg und arezzo »
- **8 mots** (pos 12522) : « und im bistum hildesheim zöllner wie anm nr »
- **24 mots** (pos 47644) : « pfarrgrenzen betreffende urkunden cdb iii nr schutzverleihung cdb ii nr und investitur in eine kirchenpfründe cdb iii nr und ein urteil cdb iii nr »
- **16 mots** (pos 91697) : « schlumberger cfr note tout au contraire césarée schlumberger cfr note et et acre schlumberger cfr note »
- **18 mots** (pos 179621) : « docs notum sit omnibus doc sit notum cunctis docs notum sit cunctis doc bajo arnaldo noverint universi doc »
- **48 mots** (pos 180516) : « doc asignamus doc constituimus et ordinamus doc convenimus et promittimus doc damus et concedimus docs damus et excambiamus doc donamus et stabilimus docs excambiamus damus et diffinimus doc duximus statuendum doc facimus et constituimus doc stabilimus censo sive damus doc vendimus et concambiamus doc volumus et concedimus doc »
- **9 mots** (pos 202061) : « absolvimus et concedimus ledesma cfr nota pp consuluimus mandauimus »
- **8 mots** (pos 202126) : « sententiaui peña cfr nota pp mandamos por sentencia »

### cid — cid1998 (editByCiteType(article), XML 99.98 % → HTML 99.33 %)

- **23 mots** (pos 4324) : « ambronn verwaltung urk zwei urkunden von ibidem urkk jeweils drei urkunden von ibidem urkk und ibidem urkk und eine urkunde von ibidem urk »
- **11 mots** (pos 9840) : « de cerny en laonnois ibidem de poix ibidem de rue ibidem »
- **21 mots** (pos 9995) : « ibidem beaumont sur oise ibidem beauvais ibidem bruyères en laonnois ibidem crépy en valois ibidem laon ibidem lens ibidem péronne ibidem »
- **10 mots** (pos 33770) : « codice diplomatico doc brevemente ad posterorum memoriam codice diplomatico doc »
- **16 mots** (pos 35321) : « codice diplomatico doc ad altre semplici codice diplomatico doc quando non addirittura essenziali codice diplomatico doc »
- **10 mots** (pos 66900) : « langkabel cfr ullman da plinio il giovane langkabel cfr ullman »
- **8 mots** (pos 66915) : « langkabel cfr ullman da livio langkabel cfr ullman »
- **40 mots** (pos 66954) : « langkabel cfr ullman dall epigone di florio langkabel cfr ullman da catullo langkabel cfr ullman orazio langkabel cfr ullman lucano langkabel cfr ullman ovidio langkabel cfr ullman persio langkabel cfr ullman stazio langkabel cfr ullman terenzio langkabel cfr ullman virgilio »
- **10 mots** (pos 108851) : « voir note porto voir note et loulé voir notes et »
- **8 mots** (pos 193719) : « actum anno verbi incarnat anno ab incarnatione domini »

### cjc — justinien_authenticum_notice (editByCiteType(partie,part,section), XML 100.00 % → HTML 98.69 %)

- **12 mots** (pos 17719) : « achève la fin de de tractoriis et stativis rubrique et texte manquent »
- **9 mots** (pos 25586) : « nos est envoié soit ordenee soit donnee par ordinetur »
- **12 mots** (pos 50168) : « achève la fin de de tractoriis et stativis rubrique et texte manquent »
- **9 mots** (pos 56877) : « vistement citius examinee pour ce ue por qoi il »
- **8 mots** (pos 57120) : « et se aucun veult si vero aliqui noluerint »
- **13 mots** (pos 61461) : « et la facent rendre celui ceux ce qui ele doit estre paiee et »

### editsdepacification — edits (editByCiteType(part,edit,index), XML 99.89 % → HTML 99.79 %)

- **9 mots** (pos 80857) : « feugarolles ou plutôt baix ardèche cant chomérac forteresse protestante »

### montferrand — montferrand-comptes (editByCiteType(partie,compte,index), XML 99.72 % → HTML 76.84 %)

- **8 mots** (pos 22493) : « faiont quatre lignes biffées soma xviii ii iiii »
- **12 mots** (pos 37396) : « préposition voir am abatre verbe transitif abationt abationt abatieront abatieront démolir descendre »
- **8 mots** (pos 37434) : « verbe transitif infinitif achatar verbe transitif infinitif achatar »
- **10 mots** (pos 37454) : « achastat verbe participe passé achastat achaptat verbe participe passé achaptat »
- **28 mots** (pos 37512) : « acorderont acordat verbe participe passé acordat acordat acordat acordat mettre accord acordar acordar acordar acort nom masculin accord acort adobar verbe transitif adobet adobet adobet adoberont adoberont adobes »
- **25 mots** (pos 37546) : « adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adobar adonc adverbe adont adont ainsi adonc »
- **10 mots** (pos 37576) : « afaitar afaisre nom masculin affaire afaisre afiar verbe transitif infinitif »
- **8 mots** (pos 37591) : « afiet assurer afolar verbe transitif afolet afolet endommager »
- **53 mots** (pos 37606) : « agepsios agepsios agepsios aisi adverbe aissi adverbe aissi ainsi aiso pronom démonstratif aisso pronom démonstratif aisso aysso pronom démonstratif aysso aso pronom démonstratif aso cela aiso aiso aiso aiso aiso ajornament nom masculin agornament nom masculin agornament citation en justice ajornament ajornament ajornament ajornament ajornar verbe transitif infinitif agornar verbe… »
- **19 mots** (pos 37674) : « ajornes ajornes agornat verbe participe passé agornat ajornat verbe participe passé ajornat ajornat ajornat ajornat ajornat ajornat ajornat ajornat »

### obituairestmont — obituairestmont-edition (editByCiteType(partie,mensis,calendrier,abreviation,gloss,biblio), XML 81.74 % → HTML 98.86 %)

- **8 mots** (pos 8457) : « voir annexe acte et de catherine osm mai »
- **8 mots** (pos 29690) : « et par tout ensuigant signifie suivant qui suit »
- **9 mots** (pos 34073) : « ante sacellum sanctæ claræ voir note __SEP__ fol marcius »
- **9 mots** (pos 44989) : « __SEP__ fol julius idus obiit divisio apostolorum voir introduction »

### sanctoral — sanctoral-edition (editByCiteType(section,dies), XML 100.00 % → HTML 99.07 %)

- **9 mots** (pos 7602) : « qua aqua nullis temptationum improbitatibus posset improbitatibus posset inv »
- **11 mots** (pos 21810) : « dicens dicens ei tu mecum semper eris punctus versus littera notabilior »

