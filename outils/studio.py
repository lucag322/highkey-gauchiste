#!/usr/bin/env python3
"""Programme les vidéos dans TikTok Studio web avec Playwright (remplace Codex, choix de Luca du 30/10).

Chrome installé, profil dédié hors iCloud (~/Library/Application Support/highkey-studio-chrome) : Luca s'y connecte
une fois à @highkey.gauchiste (« connexion »), le script réutilise ensuite cette session. Aucune protection anti-robot
contournée : si TikTok demande une vérification d'identité ou bloque, le script s'arrête et le dit.

Usage (toujours via uv, rien à installer) : uv run --no-project --with playwright==1.64.1 python studio.py <commande>
  connexion                         ouvre Chrome pour que Luca se connecte (une fois)
  liste                             publications de TikTok Studio (légende, créneau)
  programmer <AAAA-MM-JJ …>         vidéos en statut hd datées de ces jours (etat.json), une par une
  programmer tout                   toutes les vidéos en statut hd à 30 jours ou moins (les autres attendent)
  programmer --noms melenchon-R8,…  vidéos précises (statut hd)
  … --essai                         remplit tout (fichier, légende, date, heure) sans cliquer Programmer
  … --sans-verif                    coupe « Vérification de contenu simple » (quota ~15/jour) ; si TikTok l'a verrouillée, l'attend
  retirer <nom> "<créneau>"          supprime la programmation de cette vidéo (ex. retirer guette-G6 "3 nov., 17:30") :
                                    seulement si une seule ligne a cette légende ET ce créneau ; irréversible, sur demande de Luca
Après chaque vidéo programmée : vérifiée dans la liste de Studio, puis etat.py maj <id> statut=programmee.
Arrêt sur la limite de vérifications TikTok (~15 par jour) : relancer le lendemain, les vidéos déjà faites sont sautées.
"""
import json, re, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etat

PROFIL = Path.home() / "Library/Application Support/highkey-studio-chrome"
UPLOAD = "https://www.tiktok.com/tiktokstudio/upload"
TRACES = Path.home() / "Movies/highkey-gauchiste/_claude/studio/traces"


def navigateur(pw):
    PROFIL.mkdir(parents=True, exist_ok=True)
    ctx = pw.chromium.launch_persistent_context(str(PROFIL), channel="chrome", headless=False, viewport={"width": 1400, "height": 1000},
                                                locale="fr-FR", timezone_id="Europe/Paris")
    return ctx, (ctx.pages[0] if ctx.pages else ctx.new_page())


def champ_fichier(page):
    """Le champ fichier de la page d'import, dans la page ou dans un de ses cadres ; None si absent (pas connecté)."""
    for f in page.frames:
        if f.locator("input[type=file]").count(): return f.locator("input[type=file]").first
    return None


def connecte(page):
    return champ_fichier(page) is not None


def connexion(pw):
    ctx, page = navigateur(pw)
    page.goto(UPLOAD)
    print("Connecte-toi à @highkey.gauchiste dans la fenêtre Chrome qui vient de s'ouvrir (15 min max).", flush=True)
    fin = time.time() + 900
    while time.time() < fin:
        if any(c["name"] == "sessionid" and "tiktok.com" in c["domain"] for c in ctx.cookies()):
            page.wait_for_timeout(5000)                       # laisse Chrome écrire la session sur le disque
            print("connecté", flush=True); ctx.close(); return
        time.sleep(3)
    ctx.close(); sys.exit("pas connecté au bout de 15 min")


def explorer(pw):
    ctx, page = navigateur(pw)
    page.goto(UPLOAD); page.wait_for_timeout(8000)
    TRACES.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(TRACES / "upload.png"))
    print("url", page.url, "connecté" if connecte(page) else "PAS connecté")
    for f in page.frames:
        print("cadre", f.url[:100], "| input file :", f.locator("input[type=file]").count())
    for b in page.get_by_role("button").all()[:60]:
        print("bouton :", (b.inner_text() or "").strip()[:60])
    ctx.close()


CONTENU = "https://www.tiktok.com/tiktokstudio/content"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
LIMITE = "limite de vérifications"


class Arret(Exception):
    """TikTok refuse d'aller plus loin aujourd'hui (limite) : on arrête toute la série."""


def cle(texte):
    return re.sub(r"\s+", " ", (texte or "").lower().replace("’", "'")).strip()[:40]


def liste(page):
    """[(légende, créneau)] de toutes les publications (la page en charge 15 à la fois : on fait défiler)."""
    page.goto(CONTENU); page.wait_for_timeout(6000)
    vus = {}
    for _ in range(40):
        lignes = page.evaluate("""() => [...document.querySelectorAll('div, tr')].filter(e => /Tout le monde|Amis|Moi uniquement/.test(e.innerText)
             && e.querySelector('img') && e.innerText.length < 400 && e.children.length >= 3).map(e => e.innerText.split('\\n').map(x => x.trim()).filter(Boolean))""")
        avant = len(vus)
        for l in lignes:
            if len(l) >= 3: vus.setdefault(cle(l[1]), (l[1], l[2]))
        defiler(page)
        if len(vus) == avant and _ > 5: break
    return list(vus.values())


def defiler(page):
    page.evaluate("""() => { for (const e of document.querySelectorAll('*')) { const st = getComputedStyle(e);
          if (/(auto|scroll)/.test(st.overflowY) && e.scrollHeight > e.clientHeight + 50) e.scrollTop += 800; } }""")
    page.wait_for_timeout(1200)


def retirer(pw, nom, creneau):
    """Supprime une programmation : ligne trouvée par sa légende, créneau vérifié, menu « … » > Supprimer > Supprimer."""
    ids = [(i, e) for i, e in etat.lire().items() if Path(e.get("fichier", "")).stem == nom]
    if len(ids) != 1: sys.exit(f"{nom} : introuvable dans l'état")
    id, e = ids[0]; debut = e["legende"][:30]
    ctx, page = navigateur(pw)
    page.goto(CONTENU); page.wait_for_timeout(6000)
    lignes = []
    for _ in range(40):
        lignes = page.evaluate("""t => { const c = [...document.querySelectorAll('div, tr')].filter(e => e.innerText.includes(t)
              && /Tout le monde|Amis|Moi uniquement/.test(e.innerText) && e.querySelector('img') && e.querySelectorAll('button').length >= 2);
              const lignes = c.filter(e => !c.some(f => f !== e && e.contains(f)));
              lignes.forEach((e, k) => e.setAttribute('data-cible', k)); if (lignes[0]) lignes[0].scrollIntoView({block: 'center'});
              return lignes.map(e => e.innerText); }""", debut)
        if lignes: break
        defiler(page)
    if len(lignes) != 1 or creneau not in lignes[0]:
        ctx.close(); sys.exit(f"rien supprimé : {len(lignes)} ligne(s) « {debut}… », créneau attendu {creneau!r} : {[l.replace(chr(10), ' | ')[:120] for l in lignes]}")
    page.locator("[data-cible='0'] button").last.click(); page.wait_for_timeout(800)
    page.get_by_text("Supprimer", exact=True).first.click(); page.wait_for_timeout(1200)
    page.get_by_role("dialog").get_by_role("button", name="Supprimer").click(); page.wait_for_timeout(4000)
    restant = [l for l, _ in liste(page) if cle(l).startswith(cle(debut))]
    ctx.close()
    if restant: sys.exit(f"{nom} toujours dans la liste de Studio — {restant}")
    etat.maj(id, statut="retiree"); print(f"{nom} ({creneau}) supprimée de TikTok Studio")


def trace(page, nom):
    TRACES.mkdir(parents=True, exist_ok=True); page.screenshot(path=str(TRACES / f"{nom}.png")); return TRACES / f"{nom}.png"


def legende_de(e):
    return f"{e['legende']} {e['hashtags']}".strip()


def ecrire_legende(page, texte):
    """Colle la légende (taper au clavier désynchronise l'éditeur de TikTok), puis vérifie ce qui est affiché."""
    ed = page.locator(".public-DraftEditor-content").first
    for _ in range(2):
        ed.click(); page.keyboard.press("Meta+A"); page.keyboard.press("Backspace"); page.wait_for_timeout(300)
        page.evaluate("t => navigator.clipboard.writeText(t)", texte)
        page.keyboard.press("Meta+V"); page.wait_for_timeout(800); page.keyboard.press("Escape")   # ferme les suggestions de hashtags
        if cle(ed.inner_text()) == cle(texte) and ed.inner_text().split()[-1:] == texte.split()[-1:]: return
    raise RuntimeError(f"légende mal collée : {ed.inner_text()[:80]!r}")


def choisir_date(page, jour):
    champ = page.locator(".scheduled-picker input").nth(1)
    champ.click(); page.wait_for_timeout(600)
    cal = page.locator(".calendar-wrapper")
    for _ in range(3):
        mois = cal.locator(".month-title").inner_text().strip().lower(); an = int(cal.locator(".year-title").inner_text())
        if (an, MOIS.index(mois) + 1) == (jour.year, jour.month): break
        cal.locator(".arrow").nth(1).click(); page.wait_for_timeout(400)
    cases = cal.locator("span.day.valid").filter(has_text=re.compile(rf"^{jour.day}$"))
    if not cases.count(): raise RuntimeError(f"le {jour} n'est pas proposé (30 jours d'avance max)")
    (cases.first if jour.day < 15 else cases.last).click(); page.wait_for_timeout(500)
    if champ.input_value() != jour.isoformat(): raise RuntimeError(f"date affichée {champ.input_value()} au lieu de {jour}")


def choisir_heure(page, hhmm):
    hh, mm = hhmm.split(":")
    champ = page.locator(".scheduled-picker input").nth(0)
    champ.click(); page.wait_for_timeout(600)
    for cote, val in (("left", hh), ("right", mm)):
        o = page.locator(f".tiktok-timepicker-option-text.tiktok-timepicker-{cote}").filter(has_text=re.compile(rf"^{val}$")).first
        o.scroll_into_view_if_needed(); o.click(); page.wait_for_timeout(400)
    page.keyboard.press("Escape"); page.locator("body").click(position={"x": 5, "y": 5}); page.wait_for_timeout(400)
    if champ.input_value() != hhmm: raise RuntimeError(f"heure affichée {champ.input_value()} au lieu de {hhmm}")


def attendre_verification(page):
    """Attend la fin de la vérification de contenu : programmer avant ouvre « Publier maintenant »."""
    fin = time.time() + 30 * 60
    while time.time() < fin:
        corps = page.inner_text("body")
        if LIMITE in corps: raise Arret("limite de vérifications TikTok atteinte pour aujourd'hui")
        if "Aucun problème" in corps: return
        r = page.get_by_role("button", name="Réessayer")
        if r.count(): r.first.click()
        page.wait_for_timeout(5000)
    raise RuntimeError("vérification de contenu toujours en cours après 30 min")


def couper_verification(page):
    """Coupe « Vérification de contenu simple » (facultative, ~15 par jour) ; False si TikTok l'a verrouillée."""
    etat_switch = """() => { const t = [...document.querySelectorAll('*')].find(e => e.children.length === 0
          && /^Vérification de contenu simple/.test(e.textContent.trim()));
        let b = t; while (b && !b.querySelector('[role=switch], input[type=checkbox]')) b = b.parentElement;
        const s = b && b.querySelector('[role=switch], input[type=checkbox]'); if (!s) return null;
        s.setAttribute('data-verif', '1');
        return {on: s.getAttribute('aria-checked') === 'true' || s.checked === true,
                bloque: s.disabled || s.getAttribute('aria-disabled') === 'true'}; }"""
    s = page.evaluate(etat_switch)
    if s is None: raise RuntimeError(f"interrupteur de vérification introuvable — {trace(page, 'verif')}")
    if not s["on"]: return True
    if s["bloque"]: return False
    page.locator("[data-verif='1']").click(force=True); page.wait_for_timeout(1000)
    for b in ("Désactiver", "Confirmer", "OK"):
        d = page.get_by_role("dialog").get_by_role("button", name=b)
        if d.count(): d.first.click(); page.wait_for_timeout(800); break
    return not page.evaluate(etat_switch)["on"]


def programmer_une(page, id, e, essai, sans_verif=False):
    page.goto(UPLOAD); page.wait_for_timeout(4000)
    champ = champ_fichier(page)
    if champ is None: raise Arret("pas connecté à TikTok : lancer « studio.py connexion »")
    champ.set_input_files(str(etat.RACINE / e["fichier"]))
    page.get_by_text(re.compile("Importé")).first.wait_for(timeout=5 * 60_000)
    for b in ("J'ai compris",):
        if page.get_by_role("button", name=b).count(): page.get_by_role("button", name=b).first.click()
    ecrire_legende(page, legende_de(e))
    page.locator("input[value=schedule]").evaluate("e => (e.closest('label') || e).click()"); page.wait_for_timeout(1500)
    jour = date.fromisoformat(e["date"])
    choisir_date(page, jour); choisir_heure(page, e["heure"])
    choisir_date(page, jour)                                   # changer l'heure peut décaler la date : on revérifie
    if essai:
        print(f"  essai {id} : fichier, légende, {e['date']} {e['heure']} remplis — {trace(page, 'essai-' + id)}"); return False
    if not (sans_verif and couper_verification(page)):
        if sans_verif: print("  vérification verrouillée par TikTok : on l'attend", flush=True)
        attendre_verification(page)
    page.get_by_role("button", name="Programmer", exact=True).last.click(); page.wait_for_timeout(3000)
    if page.get_by_role("button", name="Publier maintenant").count():   # jamais : TikTok propose de publier tout de suite
        page.get_by_role("button", name="Annuler").first.click()
        raise RuntimeError(f"TikTok a proposé « Publier maintenant » : annulé — {trace(page, 'refus-' + id)}")
    page.wait_for_url(re.compile("tiktokstudio/content"), timeout=120_000)
    return True


def programmer(pw, args):
    essai, sans_verif = "--essai" in args, "--sans-verif" in args
    args = [a for a in args if a not in ("--essai", "--sans-verif")]
    edits = [(i, e) for i, e in etat.lire().items() if e.get("statut") == "hd" and e.get("fichier")]
    if args[:1] == ["--noms"]:
        voulus = args[1].split(","); edits = [(i, e) for i, e in edits if Path(e["fichier"]).stem in voulus]
    elif args != ["tout"]:
        edits = [(i, e) for i, e in edits if e.get("date") in args]
    limite = date.today() + timedelta(days=30)
    edits = [(i, e) for i, e in edits if e.get("date")]
    trop_loin = [i for i, e in edits if date.fromisoformat(e["date"]) > limite]
    if trop_loin: print("plus de 30 jours d'avance, pour plus tard :", ", ".join(trop_loin))
    edits = sorted(((i, e) for i, e in edits if i not in trop_loin), key=lambda x: (x[1]["date"], x[1]["heure"]))
    if not edits: sys.exit("aucune vidéo en statut hd pour ces critères")
    ctx, page = navigateur(pw)
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://www.tiktok.com")
    page.on("dialog", lambda d: d.accept())                     # « Quitter le site ? » après un essai : on abandonne l'import
    try:
        deja = {cle(l) for l, _ in liste(page)}
        for id, e in edits:
            if cle(legende_de(e)) in deja:
                print(f"  {id} déjà dans TikTok Studio : statut programmee"); etat.maj(id, statut="programmee"); continue
            print(f"  {id} ({Path(e['fichier']).stem}) → {e['date']} {e['heure']}", flush=True)
            try:
                if programmer_une(page, id, e, essai, sans_verif):
                    if cle(legende_de(e)) not in {cle(l) for l, _ in liste(page)}:
                        raise RuntimeError("introuvable dans la liste de Studio après Programmer")
                    etat.maj(id, statut="programmee"); print(f"  {id} programmée", flush=True)
            except Arret:
                raise
            except Exception as x:
                print(f"  {id} ÉCHEC : {x} — {trace(page, 'echec-' + id)}", flush=True)
    except Arret as x:
        print("ARRÊT :", x); ctx.close(); sys.exit(3)
    ctx.close()


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright
    commande = sys.argv[1] if len(sys.argv) > 1 else ""
    if commande not in ("connexion", "explorer", "liste", "programmer", "retirer"):
        sys.exit(__doc__)
    with sync_playwright() as pw:
        if commande == "programmer": programmer(pw, sys.argv[2:])
        elif commande == "retirer" and len(sys.argv) == 4: retirer(pw, sys.argv[2], sys.argv[3])
        elif commande == "liste":
            ctx, page = navigateur(pw)
            for l, quand in liste(page): print(f"{quand:16} {l[:90]}")
            ctx.close()
        else: {"connexion": connexion, "explorer": explorer}[commande](pw)
