# Ajoute autour de la page la même enveloppe que claude.ai (doctype, encodage, réglage pour téléphone),
# pour que la page s'affiche exactement comme l'ancienne.
import sys
f = sys.argv[1]
corps = open(f, encoding="utf-8").read()
if not corps.lstrip().lower().startswith("<!doctype"):
    tete = ('<!doctype html><html><head><meta charset=utf8><meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<style>:root{color-scheme:light;box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}'
            'html{scroll-padding-top:env(safe-area-inset-top,0px)}body{margin:0;padding:0;font:14px -apple-system,BlinkMacSystemFont,sans-serif;background:#fff;color:#000}'
            'img{max-width:100%}[hidden]:not([hidden=until-found i]){display:none!important}</style></head><body>\n')
    open(f, "w", encoding="utf-8").write(tete + corps.rstrip("\n") + "\n\n</body></html>")
print("Enveloppe OK")
