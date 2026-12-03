# Rozhodnutí o pravidlech a chování serveru

Pravidla, která protokol ani diagram neurčují. Hodnoty velkými písmeny jsou konstanty z `app/server/src/config/config.h` (časovače v sekundách).

## A. Upřesnění širších pravidel

### 1. Vyřazený hráč při 3+ hráčích

- Hráč, který po `HandEndMsg` nemá žetony, dostane `BustedMsg` (jen on) a přejde do `GAME_LOST`. Není už rozdáván (stav `OUT`).
- `BustedMsg` se posílá, jen když hra pokračuje (zbývají alespoň dva hráči se žetony). Pokud vyřazení hru ukončí, přijde `GameEndMsg` jako obvykle.
- Ve `GAME_LOST` je divák: dostává zprávy z místnosti a na konci hry `GameEndMsg` + `GameEndedMsg`. Může odejít přes `ForcedQuitMsg`.
- Divák dostává i `NewHandMsg` (nový dealer a stacky), jen s prázdným polem karet.

### 2. Výpadek během hry

Dvě nezávislé věci:

- **Zjištění výpadku.** Server výpadek pozná okamžitě (zavření nebo reset TCP), nebo po `DEFAULT_SILENCE_TIMEOUT` ticha (ping). V ten okamžik pošle všem `DisconnectMsg` a začne běžet `DEFAULT_RECONNECT_TIMEOUT`. Ostatní se to tedy nedozvědí až po vypršení reconnectu.
- **Časovač tahu (`DEFAULT_TURN_TIMEOUT`)** běží jen hráči, který je připojený. Hráč, který je připojený, ale nehraje (spí): po vypršení auto-`CHECK`/`FOLD`, není to výpadek a nikdy z toho nevznikne vyřazení.

Co se děje podle situace:

| Situace | Chování |
| --- | --- |
| odpojený hráč není na tahu | hra běží, ostatní vědí z `DisconnectMsg` |
| na odpojeného přijde řada | server pošle `YourTurnMsg`, časovač tahu neběží, hra stojí, dokud se hráč nevrátí nebo mu nevyprší `DEFAULT_RECONNECT_TIMEOUT` od výpadku |
| hráč se odpojí na tahu a výpadek je zjištěn dřív, než vyprší čas na tah | časovač tahu se zastaví, po návratu dostane hráč `StateMsg`, `YourTurnMsg` a plný `DEFAULT_TURN_TIMEOUT` |
| čas na tah vyprší dřív, než server výpadek zjistí (spojení umlklo bez zavření) | proběhne běžný auto-`CHECK`/`FOLD`, výpadek se oznámí poté |
| hráč se vrátí do `DEFAULT_RECONNECT_TIMEOUT` | `StateMsg`, ostatním `ReconnectedMsg`, hraje dál |
| `DEFAULT_RECONNECT_TIMEOUT` vyprší | hráč je složen (jeho sázky zůstávají v potu, zbylé žetony zanikají), ostatní dostanou `PlayerRemovedMsg`, hra pokračuje; zbude-li jeden hráč, hra končí |
| hra skončí, zatímco je hráč odpojený | relace odpojeného hráče končí (mimo hru se na návrat nečeká), nick se uvolní; `ReconnectMsg` pak dostane `ErrorMsg` 6 a klient se přihlásí znovu |

Odpojení tak může nejvýše zastavit hru na zbytek `DEFAULT_RECONNECT_TIMEOUT` a jen v okamžiku, kdy je řada na něm. Nikdy se nečeká `DEFAULT_TURN_TIMEOUT` + `DEFAULT_RECONNECT_TIMEOUT`. Po vypršení `DEFAULT_RECONNECT_TIMEOUT` se odpojený hráč nestává divákem (`GAME_LOST`): je odebrán a jeho relace končí (viz `protocol.md`, sekce 7). Přijde-li o žetony během odpojení, je vyřazen jako ostatní (`OUT`, `BustedMsg` nemá komu přijít). Vrátí-li se včas, `StateMsg` ho ukáže jako `OUT` a dál je divák.

### 3. `ForcedQuitMsg`

- Hráč se vrací do `LOBBY_WAITING` (bez místnosti), ostatní dostanou `PlayerRemovedMsg`.
- Jeho karty jsou složené, žetony v potu zůstávají a zbylý stack zaniká (stejně jako u vyřazení).
- Zbude-li jediný hráč, hra končí (`HandEndMsg` → `GameEndMsg` → `GameEndedMsg`).

### 4. `LOBBY_READY` mimo `IN_GAME`

- Výpadek ve `LOBBY_READY` stejně jako v ostatních lobby stavech ukončí relaci: hráč je odstraněn z místnosti, nick se uvolní.
- Obnova má smysl až od `GameStartMsg`.

### 5. Převzetí spojení při reconnectu

- `ReconnectMsg` projde jen hráči ve stavu `DISCONNECTED`, jinak `ErrorMsg` 6. Klient se opakuje každé 2–3 s, každý pokus je nové TCP spojení (počítadlo nevalidních zpráv je per spojení), nejvýše `DEFAULT_RECONNECT_TIMEOUT` od výpadku.
- Možné pozdější zpřesnění (pokročilá implementace, zatím neřešit): pokud staré spojení hráče má nezodpovězený `PingMsg` (jeden nebo více po sobě nezodpovězených `PongMsg`) a stejný nick žádá `ReconnectMsg`, server to považuje za výpadek, staré spojení zavře a reconnect provede. Zdravé spojení se tím nedotkne, protože odpovídá na ping v řádu milisekund.
- Neplatí pro `NicknameMsg`: pro obsazený nick se vrací `ErrorMsg` 3.

### 6. Side poty a počet hráčů

- Pro víc hráčů s různými stacky engine počítá side poty.
- Rozdělení: každý pot vyhrává nejlepší ruka mezi hráči, kteří do něj přispěli a nesložili. Při remíze se dělí rovnoměrně, nedělitelný zbytek žetonů dostane první vítěz po levici dealera.
- Nevyrovnaná část nejvyšší sázky se vrací hráči, který ji vsadil.

## B. Upřesnění jednodušších pravidel (více technických)

| Téma                   | Pravidlo                                                                                                                          |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Start hry              | v místnosti jsou alespoň 2 hráči a všichni jsou `LOBBY_READY`                                                                     |
| Vstup do běžící hry    | místnost ve stavu `GAME` odmítá `JoinMsg` (`ErrorMsg` 4)                                                                          |
| Po skončení hry        | všichni jdou do `LOBBY_WAITING` bez místnosti, místnost je prázdná a ve stavu `WAIT`                                              |
| Vlastnosti místností   | buy_in, max. hráčů a blindy se zadávají v konfiguraci serveru (soubor, jeden řádek = jedna místnost) a za běhu se nemění; každý hráč začíná s `buy_in` místnosti, blindy nerostou          |
| Nevalidní zprávy       | 3 po sobě jdoucí nevalidní zprávy = odpojení; platná zpráva (kromě `PongMsg`) počítadlo nuluje; cizí data a více než 512 znaků hned        |
| Pořadí míst            | pořadí vstupu do místnosti, dealer se posouvá po místech dokola a přeskakuje vyřazené                                             |
| První dealer           | místo 0, tedy hráč, který do místnosti vstoupil první                                                                             |
| Rozdávání              | po jedné kartě dokola, začíná hráč vlevo od dealera; karty se nespalují                                                          |
| Heads-up (2 hráči)     | dealer je zároveň small blind, preflop jde první on, po flopu jde první big blind                                                 |
| Pořadí tahů            | preflop začíná hráč po big blindu, další kola hráč po dealerovi                                                                   |
| `CHECK` / `CALL`       | `CHECK` jen při `toCall = 0`, `CALL` jen při `toCall > 0`; `CALL` s menším stackem než `toCall` je all-in call                    |
| `FOLD`                 | povolený vždy, i když by šel `CHECK`                                                                                              |
| `RAISE`                | `amount` musí být alespoň `minRaise` a nejvýše sázka hráče + stack; menší `amount` je platný jen jako all-in (celý zbytek stacku) |
| `minRaise`             | aktuální nejvyšší sázka v kole + velikost posledního zvýšení (alespoň big blind)                                                  |
| Krátký all-in          | all-in menší než `minRaise` znovu neotevírá sázení hráčům, kteří už jednali; jejich `RAISE` dostane `ActionErrorMsg` (smí jen `CALL`/`FOLD`), `YourTurnMsg` ale `minRaise` ukazuje dál, protokol zákaz zvýšení vyjádřit neumí |
| Krátký big blind       | nemá-li hráč na celý big blind, jde all-in s tím, co má; ostatní přesto dorovnávají celý big blind                                |
| Míchání                | Fisher–Yates; pro testy lze server spustit s `--seed N` (deterministické míchání)                                                 |
| Pauza mezi handami     | `DEFAULT_HAND_PAUSE` po `HandEndMsg`, aby klient stihl zobrazit výsledek                                                                           |
| Konec ruky při složení | zbývá-li jediný nesložený hráč, bere pot bez showdownu (`showdown = 0`)                                                           |
| Konec hry              | zbývá-li jediný hráč se žetony, nebo jediný hráč ve hře (po výpadcích a odchodech)                                                |
| Server plný            | celkový limit hráčů se počítá od přijetí spojení (včetně nepřihlášených); nad limit `ErrorMsg` 5 a zavření. Odpojení hráči se do limitu nepočítají, při plném serveru může být reconnect odmítnut a klient to zkouší znovu |
| Konfigurace serveru    | IP, port, počet místností, limit hráčů; pro testy také časovače (tah, ping, reconnect) jako volitelné parametry                   |
| Logování               | připojení, odpojení, vstup do místnosti, start a konec hry, tahy, chyby a nevalidní data                                          |
