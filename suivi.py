"""Suivre une passe de lancer_validations.py dans le navigateur.

    python suivi.py                 # http://127.0.0.1:8765
    python suivi.py --port 8800

Lecture seule : la page lit rapports/_travail/progression.json (écrit par le lanceur à chaque
commande), la sortie de l'outil en cours (rapports/_travail/en_cours.log) et les
rapports/Validation N/<corpus>/resultat.json déjà écrits. Elle ne lance ni n'arrête rien.
"""
import argparse
import datetime as dt
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
from grille import processus_vivant  # noqa: E402  (même dossier)
RAPPORTS = ROOT / "rapports"
TRAVAIL = RAPPORTS / "_travail"
NOMS = {"1": "Fichiers", "2": "Modifs TEI", "3": "Images", "4": "Liens",
        "5": "Affichage", "6": "Texte servi", "7": "Moisson/parité", "8": "Corpus servi"}


def lire_json(chemin):
    try:
        return json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def queue(chemin, lignes=40):
    try:
        with open(chemin, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 20000))
            texte = f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    # les barres de progression réécrivent la ligne avec \r : ne garder que leur dernier état
    return "\n".join(l.split("\r")[-1] for l in texte.splitlines()[-lignes:])


def etat():
    principal = lire_json(TRAVAIL / "progression.json") or {}
    # passe parallèle : progression.json porte la file, chaque poste a son progression_pN.json
    postes = [lire_json(f) or {} for f in principal.get("postes", [])] if principal.get("postes") else [principal]
    en_cours = []
    arretees = []
    for p in postes:
        if p.get("en_cours") and not p.get("termine") and not processus_vivant(p.get("pid")):
            # le lanceur a disparu (redémarrage, plantage, fenêtre fermée) sans écrire « termine » :
            # ce n'est plus « en cours », sinon la page tourne dans le vide indéfiniment
            arretees.append(dict(p["en_cours"], poste=p.get("poste"), pid=p.get("pid")))
            continue
        if p.get("en_cours") and not p.get("termine"):
            en_cours.append(dict(p["en_cours"], poste=p.get("poste"),
                                 journal=queue(p.get("journal") or TRAVAIL / "en_cours.log", 25)))
    terminees = sorted((x for p in postes for x in p.get("terminees", []) if p.get("passe") == principal.get("passe")),
                       key=lambda x: x.get("heure", ""))
    services = next((p["services"] for p in postes if p.get("services")), principal.get("services"))
    prog = {"passe": principal.get("passe"), "corpus": principal.get("corpus", []), "termine": principal.get("termine"),
            "services": services, "en_cours": en_cours, "terminees": terminees, "faits": principal.get("faits"),
            "paralleles": principal.get("paralleles", 1), "maj": max([p.get("maj") or "" for p in postes] or [""]),
            "interrompue": bool(arretees) and not en_cours, "arretees": arretees}
    corpus = list(prog.get("corpus") or [])
    conf = lire_json(ROOT / "corpus.json") or {"corpus": []}
    for c in conf["corpus"]:
        if c["id"] not in corpus:
            corpus.append(c["id"])
    grille = {}
    for coll in corpus:
        for n in NOMS:
            r = lire_json(RAPPORTS / ("Validation %s" % n) / coll / "resultat.json")
            if r:
                grille.setdefault(coll, {})[n] = {
                    "etat": r.get("etat"), "passe": r.get("passe"),
                    "commandes": [{"nom": x.get("nom"), "etat": x.get("etat"),
                                   "raison": x.get("raison"), "code": x.get("code")}
                                  for x in r.get("commandes", [])]}
    vivant = None
    if prog.get("maj"):
        try:
            age = (dt.datetime.now() - dt.datetime.fromisoformat(prog["maj"])).total_seconds()
        except ValueError:
            age = None
        vivant = {"age_maj": age}
    # commandes de la passe : celles des corpus déjà écrits + celles du corpus en cours de chaque poste
    joues = [x for c in grille.values() for v in c.values() if v["passe"] == prog["passe"]
             for x in v["commandes"] if x["etat"] != "non_joue"]
    ecrits = {c for c, v in grille.items() if any(x["passe"] == prog["passe"] for x in v.values())}
    joues += [x for x in terminees if x["coll"] not in ecrits]
    prog["compte"] = {"joues": len(joues), "ok": sum(x["etat"] == "ok" for x in joues),
                      "ko": sum(x["etat"] == "ko" for x in joues)}
    return {"progression": prog, "corpus": corpus, "grille": grille, "noms": NOMS,
            "vivant": vivant, "maintenant": dt.datetime.now().isoformat(timespec="seconds")}


PAGE = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Suivi des validations</title>
<style>
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1b;--mute:#6b6a66;--line:#e2e0da;--ok:#1f7a3d;--ko:#b3261e;--part:#a06200;--non:#8a8984;--run:#1d4fd8}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1d;--ink:#ecebe7;--mute:#9c9b96;--line:#34332f;--ok:#4cc27a;--ko:#ff6b5e;--part:#e0a23a;--non:#77766f;--run:#7aa2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,Segoe UI,sans-serif}
main{max-width:1280px;margin:0 auto;padding:20px 16px 40px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mute);margin:0 0 16px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-bottom:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.card b{display:block;font-size:22px}.card span{color:var(--mute);font-size:12px}
.bar{height:8px;background:var(--line);border-radius:4px;overflow:hidden;margin:6px 0 16px}.bar i{display:block;height:100%;background:var(--run);transition:width .4s}
.wrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;min-width:760px}th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:center}
th{font-size:12px;color:var(--mute);font-weight:600}td:first-child,th:first-child{text-align:left;white-space:nowrap}
td.c{cursor:pointer;font-size:16px}td.c:hover{background:var(--bg)}
.ok{color:var(--ok)}.sans_objet{color:var(--non);font-size:12px}.ko{color:var(--ko)}.a_corriger{color:var(--part)}.partiel{color:var(--part)}.non_joue{color:var(--non)}
.vieux{opacity:.35}.run{color:var(--run);animation:p 1.2s infinite}@keyframes p{50%{opacity:.3}}
tr.actif td:first-child{font-weight:700;color:var(--run)}
.en{margin-top:16px;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px}
.en code{font-size:12px;word-break:break-all;color:var(--mute)}
pre{background:#0f0f0e;color:#d8d7d2;padding:10px;border-radius:6px;max-height:340px;overflow:auto;font-size:12px;white-space:pre-wrap;margin:8px 0 0}
.det{margin-top:16px}.det table{min-width:0}.det td{text-align:left}
.leg{color:var(--mute);font-size:12px;margin:8px 0 0}
</style></head><body><main>
<h1>Validations ÉLEC → DoTS</h1><p class="sub" id="sub">chargement…</p>
<div class="cards" id="cards"></div><div class="bar"><i id="bar" style="width:0"></i></div>
<div class="wrap"><table id="grille"></table></div>
<p class="leg">✅ mesuré sans défaut · 🟠 à corriger (rien de bloquant) · ✗ défaut bloquant · ◐ partiel · — non joué · s.o. sans objet pour ce corpus · ● en cours · grisé = résultat d'une passe antérieure. Cliquer une case pour le détail.</p>
<div class="en" id="en"></div><div class="en det" id="det" hidden></div>
</main><script>
const S={ok:"✅",a_corriger:"🟠",ko:"✗",partiel:"◐",non_joue:"—",sans_objet:"s.o."};let D=null,sel=null;
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function dur(s){s=Math.max(0,Math.round(s));const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return h?h+" h "+m+" min":m+" min "+(s%60)+" s"}
function rendre(){
 const p=D.progression||{},curs=p.en_cours||[],fin=p.terminees||[],passe=p.passe;const liste=p.corpus||[];
 const finis=liste.filter(c=>D.grille[c]&&Object.values(D.grille[c]).some(v=>v.passe===passe)).length;
 const cpt=p.compte||{joues:0,ok:0,ko:0};
 const t0=passe?new Date(passe.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)$/,"$1-$2-$3T$4:$5:$6")):null;
 const ecoule=t0?(new Date(D.maintenant)-t0)/1000:0;
 const arr=(p.arretees||[])[0];
 const etat=p.termine?"terminée":(curs.length?"en cours":(p.interrompue?"INTERROMPUE (processus "+(arr.pid||"?")+" disparu pendant "+arr.coll+" V"+arr.validation+" "+arr.nom+") — relancer avec --reprendre":"en attente"));
 const silence=D.vivant&&D.vivant.age_maj>0&&curs.length?" · dernière écriture il y a "+dur(D.vivant.age_maj):"";
 document.getElementById("sub").textContent=passe?("Passe "+passe+" — "+etat+" · "+dur(ecoule)+" · "+(p.paralleles||1)+" poste(s)"+silence):"Aucune passe lancée (rapports/_travail/progression.json absent).";
 document.getElementById("cards").innerHTML=[
  [finis+" / "+liste.length,"corpus terminés"],[curs.length,"corpus en cours"],[cpt.joues,"commandes jouées"],[cpt.ok,"commandes OK"],[cpt.ko,"commandes en échec"],
  [p.services?((p.services.api.repond?"✅":"✗")+" API · "+(p.services.app.repond?"✅":"✗")+" app"):"—","services au départ"]]
  .map(([b,s])=>`<div class="card"><b>${esc(b)}</b><span>${esc(s)}</span></div>`).join("");
 document.getElementById("bar").style.width=(liste.length?100*finis/liste.length:0)+"%";
 let h="<tr><th>Corpus</th>"+Object.entries(D.noms).map(([n,l])=>`<th>V${n}<br>${esc(l)}</th>`).join("")+"</tr>";
 for(const c of D.corpus){
  const cur=curs.find(x=>x.coll===c);h+=`<tr class="${cur?"actif":""}"><td>${esc(c)}${cur&&cur.poste?" <small>("+esc(cur.poste)+")</small>":""}${liste.includes(c)?"":" <small class='non_joue'>(hors passe)</small>"}</td>`;
  for(const n of Object.keys(D.noms)){
   const r=(D.grille[c]||{})[n];let txt="·",cls="non_joue";
   const live=fin.filter(x=>x.coll===c&&x.validation===n);
   if(cur&&cur.validation===n){txt="●";cls="run"}
   else if(r&&r.passe===passe){txt=S[r.etat]||"?";cls=r.etat}
   else if(live.length){const e=live.some(x=>x.etat==="ko")?"ko":(live.some(x=>x.etat==="a_corriger")?"a_corriger":"ok");txt=S[e];cls=e+" run"}
   else if(r){txt=S[r.etat]||"?";cls=r.etat+" vieux"}
   h+=`<td class="c ${cls}" data-c="${esc(c)}" data-n="${n}" title="${esc(r?("passe "+r.passe):"")}">${txt}</td>`}
  h+="</tr>"}
 document.getElementById("grille").innerHTML=h;
 const en=document.getElementById("en");
 en.innerHTML=curs.length?curs.map(cur=>`<p><b>${esc(cur.poste||"En cours")} :</b> ${esc(cur.coll)} · V${esc(cur.validation)} ${esc(D.noms[cur.validation])} · <b>${esc(cur.nom)}</b> depuis ${dur((new Date(D.maintenant)-new Date(cur.debut))/1000)}<br><code>${esc(cur.commande)}</code></p><pre>${esc(cur.journal||"(pas encore de sortie)")}</pre>`).join("")
  :(fin.length?`<b>Dernières commandes</b>`+"<pre>"+esc(fin.slice(-15).reverse().map(x=>`${x.heure}  ${x.coll}  V${x.validation}  ${x.nom}  ${S[x.etat]||x.etat}${x.raison?"  ("+x.raison+")":""}`).join("\n"))+"</pre>":"Rien en cours.");
 if(sel)detail(...sel);
}
function detail(c,n){sel=[c,n];const r=(D.grille[c]||{})[n],fin=(D.progression.terminees||[]).filter(x=>x.coll===c&&x.validation===n);
 const lignes=r?r.commandes:fin.map(x=>({nom:x.nom,etat:x.etat,raison:x.raison,code:x.code}));
 const el=document.getElementById("det");el.hidden=false;
 el.innerHTML=`<b>${esc(c)} — V${n} ${esc(D.noms[n])}</b>${r?" · passe "+esc(r.passe)+" · <a href='/rapport?v="+n+"&c="+encodeURIComponent(c)+"' target='_blank'>resultat.md</a>":" · passe en cours"}`+
 "<table><tr><th>Commande</th><th>État</th><th>Détail</th></tr>"+(lignes.length?lignes.map(x=>`<tr><td>${esc(x.nom)}</td><td class="${x.etat}">${S[x.etat]||esc(x.etat)}</td><td>${esc(x.raison||(x.code!=null?"code "+x.code:""))}</td></tr>`).join(""):"<tr><td colspan=3>rien encore</td></tr>")+"</table>"}
document.addEventListener("click",e=>{const td=e.target.closest("td.c");if(td)detail(td.dataset.c,td.dataset.n)});
async function tick(){try{D=await (await fetch("/etat")).json();rendre()}catch(e){document.getElementById("sub").textContent="suivi.py ne répond plus"}}
tick();setInterval(tick,3000);
</script></body></html>"""


class Gestion(BaseHTTPRequestHandler):
    def envoyer(self, corps, type_):
        donnees = corps.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", type_ + "; charset=utf-8")
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(donnees)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            self.envoyer(PAGE, "text/html")
        elif url.path == "/etat":
            self.envoyer(json.dumps(etat(), ensure_ascii=False), "application/json")
        elif url.path == "/rapport":
            q = parse_qs(url.query)
            v, c = q.get("v", [""])[0], q.get("c", [""])[0]
            chemin = RAPPORTS / ("Validation %s" % v) / c / "resultat.md"
            if v in NOMS and c and "/" not in c and "\\" not in c and ".." not in c and chemin.is_file():
                self.envoyer(chemin.read_text(encoding="utf-8", errors="replace"), "text/plain")
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    print("Suivi : http://127.0.0.1:%d" % a.port)
    ThreadingHTTPServer(("127.0.0.1", a.port), Gestion).serve_forever()


if __name__ == "__main__":
    main()
