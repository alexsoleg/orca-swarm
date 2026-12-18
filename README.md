# Orca Swarm

**Reparteix una feina entre agents de Codex i Claude Code dins d’Orca i comprova que els canvis funcionen junts.** El coordinador decideix quantes tasques poden avançar alhora, assigna els fitxers, segueix els bloquejos i demana una revisió independent abans de donar el resultat per bo.

> `$orca-swarm implementa els importadors CSV i JSON amb un màxim de quatre programadors. Comprova que tots dos generen els mateixos registres i que els imports es conserven al cèntim.`

En aquest exemple, **quatre és el límit**. Si només hi ha dues peces independents, el coordinador pot començar amb dos programadors. Si les dues implementacions depenen d’un canvi al mateix fitxer, primer resol la part comuna.

## Quan convé cada opció?

| | Orchestration d’Orca | Orca Swarm · aquesta skill | Swarm d’Antigravity |
|---|---|---|---|
| **Quan la triaria** | Encarregar una tasca a un agent concret, coordinar dependències o enviar un missatge. | Repartir una implementació entre proveïdors, controlar la concurrència i validar el resultat integrat. | Treballar amb un equip dins d’Antigravity i seguir la conversa al seu tauler. |
| **Qui coordina** | El xat que dirigeix l’execució defineix tasques, responsables i condicions. | El xat aplica un procediment comú sobre les ordres natives d’Orca. També integra els canvis i repeteix les proves. | El xat principal distribueix la feina i delega l’execució tècnica. |
| **Models** | Es poden especificar agent, model i esforç en cada encàrrec compatible. | Selecció segons el rol, els models disponibles i el marge de quota de Codex i Claude Code. | Per defecte els agents hereten el model del xat. Es pot demanar un altre model disponible al selector. |
| **Quants agents** | El coordinador decideix quins agents inicia. | El límit combina peces independents, feina en curs, quota i màxims per equip i proveïdor. | El coordinador forma l’equip segons la tasca i pot crear grups d’agents. |
| **Comunicació** | Bústies, preguntes, respostes, grups i missatges directes. | Usa la missatgeria d’Orca. El coordinador manté un tauler privat de l’execució, comparteix decisions i conserva els rebuts. | Els agents es mencionen en un tauler comú visible des de la interfície i la CLI. |
| **Bloquejos** | Orca supervisa els agents i comunica incidències de l’execució. | Un temporitzador local detecta esperes circulars, inactivitat i terminis vençuts. Consulta l’estat d’Orca quan cal. | L’agent monitor intervé si tot l’equip queda inactiu abans d’acabar. |
| **Màquines** | Permet dirigir encàrrecs a servidors aparellats amb Orca. | Distribueix peces entre els equips autoritzats que tenen el projecte preparat. | Funciona dins dels entorns d’Antigravity, inclosos els seus agents remots. |
| **Revisió** | El coordinador pot definir revisions i condicions d’aprovació. | Un agent diferent revisa el conjunt. L’empremta SHA-256 vincula el veredicte al commit de base i als canvis que s’han provat. | El verificador revisa els canvis, executa les proves i comunica els problemes als autors. |
| **Consum** | La informació disponible depén de l’agent i del sistema d’execució. | Compta els tokens observats per tasca, agent i proveïdor. Indica si el recompte és parcial o desconegut. | Cada agent consumeix quota mentre treballa. Els agents en espera al tauler dormen. |

**Orca Swarm utilitza Orchestration d’Orca** per iniciar agents, enviar missatges i accedir als equips aparellats. El repartiment per quota, el seguiment de decisions i la verificació conjunta els aporta aquesta skill. El tauler és un fitxer Markdown gestionat pel coordinador. Els agents reben un resum i poden demanar actualitzacions. Si prefereixes veure totes les converses en directe dins d’Antigravity, usa el seu `/swarm`.

La comparació es basa en la [guia oficial d’Orchestration d’Orca](https://github.com/stablyai/orca/blob/main/docs/site/content/docs/cli/orchestration.mdx), la [documentació de Swarm d’Antigravity](https://antigravity.google/docs/swarm/) i les [instruccions d’aquesta skill](SKILL.md). Les opcions concretes depenen de la versió instal·lada.

## Com funciona una ronda

1. **Acordar el resultat.** El coordinador comprova la branca, el commit inicial, els canvis previs i les proves que han de passar. Cada fitxer té un únic responsable.
2. **Triar l’equip.** El selector comprova els models i la quota. El treball sense plaça queda pendent per a la ronda següent.
3. **Treballar en paral·lel.** Cada programador treballa en una còpia de Git separada. Una decisió que afecta tot l’equip es distribueix als agents actius. Les respostes individuals queden fora del resum compartit.
4. **Resoldre incidències.** Un avís d’inactivitat demana una comprovació. Si una màquina deixa de respondre, es conserva la reserva fins que es pot confirmar què ha passat.
5. **Integrar i revisar.** El coordinador inspecciona els canvis i els reuneix en una còpia d’integració. Un revisor independent executa les proves. Si cal corregir alguna cosa, s’obri un nou encàrrec i es torna a revisar.
6. **Verificar i informar.** El coordinador repeteix les proves sobre els mateixos canvis i comunica les limitacions i el consum observat.

| Funció | Models previstos |
|---|---|
| Programar | GPT Sol i Claude Sonnet |
| Planificar i revisar | GPT Astra o Claude Opus |
| Consultar una decisió difícil | Claude Fable, en una consulta separada |
| Llegir fitxers concrets | Claude Haiku |

El selector busca versions disponibles de cada família. Usa només proveïdors autoritzats. Si falten quota, credencials o una versió compatible, ho indica i ajorna la feina afectada.

## Instal·lació i ús

Calen Orca en execució, Git, Python 3.9 o posterior i una sessió iniciada als proveïdors que faràs servir. El coordinador admet macOS i Linux. Instal·la també les guies natives `orca-cli` i `orchestration` d’Orca.

Clona el repositori en una carpeta estable i entra-hi.

```sh
git clone https://github.com/alexsoleg/orca-swarm.git
cd orca-swarm
```

Pots enllaçar la skill a les eines que utilitzes. Des de la carpeta de la skill, aquestes ordres preserven qualsevol instal·lació anterior i indiquen quins destins ja existeixen.

```sh
if test -f SKILL.md && test -f launch.py && test -f board.py; then
  for root in "$HOME/.agents/skills" "$HOME/.claude/skills" "$HOME/.gemini/config/skills"; do
    mkdir -p "$root" || exit 1
    if test -e "$root/orca-swarm" || test -L "$root/orca-swarm"; then
      printf 'Ja existeix %s\n' "$root/orca-swarm"
    else
      ln -s "$PWD" "$root/orca-swarm" || exit 1
    fi
  done
fi
```

Per actualitzar-la, executa `git pull --ff-only` des de la carpeta clonada. Per comprovar la instal·lació, executa `python3 -B -m unittest discover -s tests`.

Obri una sessió nova dins d’Orca. A Codex pots escriure `$orca-swarm` i a Claude Code `/orca-swarm`. També pots demanar-ho en llenguatge natural. Si el client permet seleccionar skills automàticament, l’agent pot triar-la quan la delegació està autoritzada i hi ha peces independents. Una consulta curta o una correcció senzilla normalment es resol directament.

### Exemples

- **Només planificar** · «Amb Orca Swarm, proposa un repartiment entre agents segons la quota disponible. No inicies cap agent.»
- **Treball local** · «Usa Orca Swarm amb un màxim de tres programadors en aquest ordinador. Separa el lector, l’exportador i les proves de compatibilitat.»
- **Dos ordinadors** · «Usa Orca Swarm amb dues places locals i dues al servidor aparellat. Si no hi ha prou quota, deixa les tasques pendents. Revisa el resultat complet.»

## Configuració i límits

Per defecte el treball és local, amb un màxim de **sis agents i tres per proveïdor**. Pots fixar un límit inferior en la petició o ajustar els màxims en una còpia privada de [hosts.example.json](hosts.example.json).

| Opció | Efecte |
|---|---|
| `maxWorkers` | Màxim total simultani, incloses les reserves anteriors. |
| `perProvider` | Límit propi de Codex i de Claude Code. |
| `marginPerWorker` | Marge en punts percentuals de quota per admetre un agent. El valor inicial és 10. |
| `hosts` | Llista completa d’equips autoritzats, proveïdors i places. Si la defineixes, inclou `local` si també vols treball local. |
| `--count`, `--host`, `--agent` | Permeten acotar la concurrència, l’equip i el proveïdor des de la línia d’ordres. |

Per a treball remot, substitueix els identificadors d’exemple pels d’Orca i comprova el mateix commit als dos equips. La configuració remota pressuposa comptes compartits amb el coordinador. Afegir màquines no multiplica la quota. El trasllat de canvis i comptadors requereix una connexió autoritzada.

El selector reserva 20 punts de quota i 10 més al proveïdor del coordinador. Quan hi ha empat de marge i activitat, pot usar el consum observat del mateix rol per decidir el repartiment. És una estimació de capacitat. El cost final depén del treball i del proveïdor.

## On es veuen els resultats?

Cada execució té un directori privat fora del projecte. El coordinador hi desa `board.md` amb l’estat i les decisions, `usage.json` amb els comptadors, i els rebuts de cada encàrrec i missatge. No publiques aquest directori.

Els totals inclouen la memòria cau dins de l’entrada i el raonament dins de l’eixida. Queden fora el coordinador i el treball auxiliar que no es pot atribuir. Si falta evidència, el consum queda marcat com a parcial o desconegut. Per interpretar els rebuts, recuperar una execució o comprovar l’empremta de la revisió, consulta la [guia operativa](SKILL.md).
