# Aplikační protokol – Poker (Texas Hold'em No-Limit) přes TCP

Návrh. Názvy zpráv odpovídají stavovému diagramu `state_machine.puml`. Pravidla hry a rozhodnutí, která z protokolu nevyplývají, jsou v `decisions_about_game_rules.md`.

## 1. Konstanty

Hodnoty velkými písmeny jsou konstanty z `app/server/src/config/config.h`. Časovače jsou v sekundách. Jde o výchozí hodnoty, pro testy je lze změnit parametry serveru.

| Konstanta               | Hodnota   |
| ----------------------- | --------- |
| Minimum hráčů pro hru   | 2         |
| Interval `PingMsg`      | `DEFAULT_PING_INTERVAL`     |
| Ticho = výpadek         | `DEFAULT_SILENCE_TIMEOUT`   |
| Limit na tah            | `DEFAULT_TURN_TIMEOUT`      |
| Reconnect timeout       | `DEFAULT_RECONNECT_TIMEOUT` |
| Pauza mezi handami      | `DEFAULT_HAND_PAUSE`        |
| Max. délka řádku od klienta | 512 znaků  |
| Max. délka řádku od serveru | 4096 znaků |

### Místnosti

Počet místností a jejich vlastnosti určuje konfigurace serveru, ne protokol. Každá místnost má pevné vlastnosti po celou dobu běhu serveru:

| Vlastnost                | Omezení                                      |
| ------------------------ | -------------------------------------------- |
| `roomId`                 | pořadí v konfiguraci, od 1                   |
| `buy_in` (počáteční stack) | `uint`, přesně `BUY_IN_BB` × BB (hráč přisedá vždy s maximem) |
| Max. hráčů               | `MIN_ROOM_PLAYERS`–`MAX_ROOM_PLAYERS`        |
| SB                       | `uint`, `MIN_SB`–`MAX_SB`, SB < BB           |
| BB                       | `uint`, `MIN_BB`–`MAX_BB`                    |

Klient vlastnosti zjistí z `RoomListMsg` (a zapamatuje si je), z `ReadyMsg` ani z her je dál nepřenáší. Blindy jsou v místnosti stále stejné. Za běhu se mění jen aktuální počet hráčů a stav (`WAIT` / `GAME`).

Server načte místnosti ze souboru zadaného parametrem `--rooms-file` (jeden řádek = jedna místnost, formát `buy_in max_hráčů sb bb`, prázdné řádky a řádky začínající `#` se přeskakují), nebo použije vestavěnou výchozí sadu. Místností je nejvýše `MAX_ROOMS`. Limit hráčů serveru, IP a port jsou parametry spuštění.

Příklad `rooms.conf`:

```
2000 6 10 20
5000 4 25 50
1000 2 5 10
```

## 2. Formát zprávy

Textový protokol, jedna zpráva = jeden řádek zakončený `\n`:

```
PKR;NazevZpravy;arg1;arg2;...\n
```

- Rámování oddělovačem: zpráva končí prvním `\n`. Příjemce skládá řádky z proudu bajtů (jedna dávka TCP dat z recv() může obsahovat část řádku i několik řádků). Příjemce toleruje a odstraní `\r` před `\n`.
- `PKR` je magic prefix.
- Argumenty se oddělují `;`, položky seznamu `,`, dvojice (části položky) `:`.
- Kódování ASCII (tisknutelné znaky 0x20–0x7E), max. 512 znaků včetně `\n` u zpráv od klienta a 4096 znaků u zpráv od serveru (kvůli seznamu místností a `StateMsg`).
- Znaky `;` `,` `:` `\n` se v datech nevyskytují. Klient nikdy neposílá volný text, jen hodnoty z níže uvedených typů, proto escapování není potřeba. Texty v `ErrorMsg` a `ActionErrorMsg` generuje server, jsou **anglicky** a tyto znaky neobsahují. Slouží jen k zobrazení uživateli a do logu, klient se řídí kódem a stavem, ne textem.
- Argument může být prázdný (dva `;` za sebou, nebo `;` na konci řádku). Je to povoleno jen u argumentů označených jako „může být prázdný".
- Počet argumentů je pro každou zprávu pevný. Jiný počet je chybný formát.
- Názvy zpráv jsou case-sensitive.

### Datové typy

| Typ      | Definice                                                                                               |
| -------- | ------------------------------------------------------------------------------------------------------ |
| `nick`   | 3–16 znaků `[A-Za-z0-9_]`, rozlišuje velikost písmen, identifikuje hráče                               |
| `uint`   | nezáporné celé číslo v desítkové soustavě, bez znaménka a bez vedoucích nul (kromě `0`), max. 9 číslic |
| `roomId` | `uint`, 1 až `N` (počet místností serveru)                                                             |
| `card`   | 2 znaky: hodnota `2-9,T,J,Q,K,A` + barva `S,H,D,C` (např. `AS`, `TH`)                                  |
| `cards`  | seznam `card` oddělených `,` (např. `AS,KD`)                                                           |
| `bool`   | `0` / `1`                                                                                              |
| `akce`   | `FOLD`, `CHECK`, `CALL`, `RAISE` (v `PlayerActionMsg` navíc `SB`, `BB`)                                |
| `stav`   | stav hráče v ruce: `ACTIVE`, `FOLDED`, `ALLIN`, `DISC`, `OUT`                                          |

## 3. Zprávy klient → server

Každý požadavek dostane odpověď. `PongMsg` je sám odpovědí na `PingMsg` a další odpověď nemá.

| Zpráva           | Argumenty      | Odpověď                                  | Platná ve stavu              | Význam                                               |
| ---------------- | -------------- | ---------------------------------------- | ---------------------------- | ---------------------------------------------------- |
| `NicknameMsg`    | nick           | `NicknameOkMsg` / `ErrorMsg`             | CONNECTED                    | přihlášení, přechod do lobby                         |
| `ReconnectMsg`   | nick           | `StateMsg` / `ErrorMsg`                  | CONNECTED                    | návrat do hry po výpadku                             |
| `RoomsMsg`       | –              | `RoomListMsg`                            | LOBBY_WAITING                | seznam místností (klient obnovuje sám)               |
| `JoinMsg`        | roomId         | `AckMsg` / `ErrorMsg`                    | LOBBY_WAITING, bez místnosti | vstup do místnosti                                   |
| `LeaveMsg`       | –              | `AckMsg` / `ErrorMsg`                    | LOBBY_WAITING, v místnosti   | odchod z místnosti                                   |
| `ReadyMsg`       | –              | `AckMsg` / `ErrorMsg`                    | LOBBY_WAITING, v místnosti   | připraven ke hře; stack = buy_in místnosti           |
| `ReadyCancelMsg` | –              | `AckMsg` / `ErrorMsg`                    | LOBBY_READY                  | zrušení připravenosti                                |
| `ActionMsg`      | akce [;amount] | `AckMsg` / `ActionErrorMsg` / `ErrorMsg` | HAND_DECISION                | tah hráče; `amount` jen u `RAISE`                    |
| `ForcedQuitMsg`  | –              | `AckMsg` / `ErrorMsg`                    | IN_GAME                      | odchod z běžící hry                                  |
| `CorrectQuitMsg` | –              | `AckMsg` / `ErrorMsg`                    | LOBBY_WAITING                | korektní odhlášení; je-li hráč v místnosti, nejdřív ji opustí (ostatním `RoomInfoMsg`); server po `AckMsg` zavře spojení |
| `PongMsg`        | –              | –                                        | libovolný                    | odpověď na `PingMsg`                                 |

`ActionMsg` pro `FOLD`, `CHECK`, `CALL` nemá druhý argument, pro `RAISE` ho má povinně.

## 4. Zprávy server → klient

| Zpráva             | Argumenty                                 | Význam                                                                                                  |
| ------------------ | ----------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `AckMsg`           | –                                         | obecné potvrzení požadavku                                                                              |
| `ErrorMsg`         | kód;text                                  | chyba, viz sekce 6                                                                                      |
| `ActionErrorMsg`   | text                                      | neplatný tah, hráč zůstává na tahu                                                                      |
| `NicknameOkMsg`    | –                                         | přihlášení OK, hráč je v lobby                                                                          |
| `RoomListMsg`      | id:hráčů:max:stav:buyin:sb:bb,...         | stav = `WAIT` / `GAME`; `max`, `buyin`, `sb`, `bb` jsou pevné vlastnosti místnosti                      |
| `RoomInfoMsg`      | roomId;nick:ready,...                     | obsazení místnosti, ready = `bool`                                                                      |
| `GameStartMsg`     | dealer;hráči;cards                        | začátek hry; `hráči` = `nick:stack,...` v pořadí míst, stacky před blindy; `cards` = vlastní 2 karty    |
| `NewHandMsg`       | dealer;hráči;cards                        | nová hand; `hráči` jako výše (vyřazení mají stack 0)                                                    |
| `YourTurnMsg`      | nick;toCall;minRaise;timeout              | kdo je na tahu (posílá se všem); timeout v s                                                            |
| `PlayerActionMsg`  | nick;akce;amount;stack;pot                | provedený tah nebo blind (všem)                                                                         |
| `BoardMsg`         | cards                                     | celý společný board (3, 4 nebo 5 karet)                                                                 |
| `HandEndMsg`       | showdown;výhry;ukázané                    | konec handy; `výhry` = `nick:částka,...`; `ukázané` = `nick:ASKD,...` (karty slepeně), může být prázdné |
| `GameEndMsg`       | vítěz                                     | konec hry                                                                                               |
| `GameEndedMsg`     | –                                         | hráči jsou vráceni do lobby (bez místnosti)                                                             |
| `DisconnectMsg`    | nick                                      | protihráč krátkodobě nedostupný                                                                         |
| `ReconnectedMsg`   | nick                                      | protihráč se vrátil                                                                                     |
| `PlayerRemovedMsg` | nick                                      | protihráč dlouhodobě nedostupný nebo odešel, vyřazen ze hry                                             |
| `BustedMsg`        | –                                         | hráč přišel o všechny žetony, hra pokračuje bez něj; posílá se jen jemu (viz sekce 8)                   |
| `StateMsg`         | roomId;sb;bb;dealer;naTahu;pot;board;cards;hráči | snapshot po `ReconnectMsg`; `naTahu` a `board` mohou být prázdné; v pauze mezi rukama jsou `pot` i sázky 0; `cards` prázdné u vyřazeného; `hráči` = `nick:stack:bet:stav,...` |
| `PingMsg`          | –                                         | kontrola spojení                                                                                        |

### Význam číselných argumentů

- **`amount` v `ActionMsg` (RAISE) a `PlayerActionMsg`**: celková sázka hráče v aktuálním sázkovém kole po provedení tahu („raise to"). U `SB` a `BB` výše blindu. U `FOLD` a `CHECK` aktuální sázka hráče v kole.
- **`toCall`** (`YourTurnMsg`): kolik žetonů musí hráč ještě přidat, aby vyrovnal.
- **`minRaise`** (`YourTurnMsg`): nejmenší povolená hodnota `amount` pro `RAISE`. Největší povolená hodnota je aktuální sázka hráče + jeho stack (all-in).
- **`pot`**: všechny žetony ve hře včetně sázek v aktuálním kole.
- **`stack`**: zbývající žetony hráče po tahu.
- **`bet`** (`StateMsg`): sázka hráče v aktuálním kole.
- **`výhry`** (`HandEndMsg`): kolik žetonů hráč v ruce získal, včetně vrácené nevyrovnané sázky. Hráči s nulou se neuvádějí.
- **`timeout`**: počet sekund, které hráč na tah má.

### Stav hráče (`stav`)

Datový atribut hráče, ne stav automatu. Server ho drží u každého hráče v ruce, protokol ho přenáší jen ve `StateMsg`. Klient si ho vede sám z běžných zpráv a `StateMsg` je jeho snapshot.

| Hodnota   | Význam                                                       | Kdy se nastaví                                              |
| --------- | ------------------------------------------------------------ | ----------------------------------------------------------- |
| `ACTIVE`  | je v ruce a může jednat                                      | na začátku ruky u hráčů se žetony                           |
| `FOLDED`  | složil                                                       | `FOLD` nebo auto-fold                                       |
| `ALLIN`   | vsadil všechny žetony, nejedná, o pot dál soutěží            | po tahu, po kterém je stack 0                               |
| `DISC`    | je odpojený (přepisuje předchozí hodnotu)                    | při výpadku, po reconnectu se vrací předchozí hodnota       |
| `OUT`     | vyřazený, stack 0, divák                                     | po `BustedMsg`                                              |

Na začátku nové ruky se `FOLDED` a `ALLIN` vrací na `ACTIVE` (mají-li hráči žetony).

Vztah k pod-stavu klienta po `StateMsg` (podle `stav` vlastního nicku a `pot`): `OUT` → `GAME_LOST`; jinak `pot = 0` (pauza mezi rukama) → `HAND_FINISH`; `FOLDED` → `HAND_FOLDED`; `ACTIVE` a `ALLIN` → `HAND_WAITING`.

Server hodnoty používá pro herní logiku: ruka končí, když zbývá nejvýše jeden hráč, který není `FOLDED`. Sázkové kolo končí, když všichni `ACTIVE` vyrovnali sázku. `ALLIN` hráč se na tah neptá. Zbývá-li jediný `ACTIVE` a ostatní jsou `ALLIN`, server jen rozdá zbytek boardu. Poty se dělí mezi `ACTIVE` a `ALLIN`.

Klient hodnotu aktualizuje takto: `PlayerActionMsg` s `FOLD` → `FOLDED`, `PlayerActionMsg` se `stack = 0` → `ALLIN`, `DisconnectMsg` / `ReconnectedMsg` → nastaví / zruší `DISC`, `BustedMsg` (vlastní) → `OUT`.

### Kdy se posílají `PlayerActionMsg` a `BoardMsg`

- **`PlayerActionMsg`** dostanou všichni v místnosti včetně hráče, který tah provedl. Posílá se po každém platném `ActionMsg`, po auto-foldu / auto-checku při vypršení času a na začátku ruky pro blindy (`SB`, `BB`). `AckMsg` je jen soukromé potvrzení tomu, kdo tah poslal. Klient svůj stav (stack, pot) mění vždy až z `PlayerActionMsg`, nikdy z vlastního odeslaného `ActionMsg`, takže vlastní i cizí tahy, blindy a auto-akce vyřizuje stejná cesta.
- **`BoardMsg`** dostanou všichni v místnosti po skončení sázkového kola: flop (3 karty), turn (4), river (5). Na preflopu se neposílá. Obsahuje vždy celý board. Posílá se mezi posledním `PlayerActionMsg` kola a prvním `YourTurnMsg` dalšího kola. Pokud jsou všichni zbývající hráči all-in, přijdou za sebou bez `YourTurnMsg` mezi nimi.

## 5. Příklady

Hráč `honza` je dealer a small blind, `petr` big blind. Řádky označené `S→honza` a `S→petr` jsou stejné zprávy poslané různým klientům, ostatní zprávy se posílají všem v místnosti.

```
C: PKR;NicknameMsg;honza
S: PKR;NicknameOkMsg
C: PKR;RoomsMsg
S: PKR;RoomListMsg;1:0:6:WAIT:2000:10:20,2:0:4:WAIT:5000:25:50,3:0:2:WAIT:1000:5:10
C: PKR;JoinMsg;1
S: PKR;AckMsg
S: PKR;RoomInfoMsg;1;honza:0
C: PKR;ReadyMsg
S: PKR;AckMsg
S: PKR;RoomInfoMsg;1;honza:1
   ... petr se připojí a je ready ...
S: PKR;RoomInfoMsg;1;honza:1,petr:1
S→honza: PKR;GameStartMsg;honza;honza:2000,petr:2000;AS,KD
S→petr:  PKR;GameStartMsg;honza;honza:2000,petr:2000;7C,2H
S: PKR;PlayerActionMsg;honza;SB;10;1990;10
S: PKR;PlayerActionMsg;petr;BB;20;1980;30
S: PKR;YourTurnMsg;honza;10;40;30
C(honza): PKR;ActionMsg;RAISE;60
S: PKR;AckMsg
S: PKR;PlayerActionMsg;honza;RAISE;60;1940;80
S: PKR;YourTurnMsg;petr;40;100;30
C(petr): PKR;ActionMsg;FOLD
S: PKR;AckMsg
S: PKR;PlayerActionMsg;petr;FOLD;20;1980;80
S: PKR;HandEndMsg;0;honza:80;
   ... pauza DEFAULT_HAND_PAUSE ...
S→honza: PKR;NewHandMsg;petr;honza:2020,petr:1980;QH,QD
```

Reconnect hráče `petr` (nové TCP spojení):

```
C: PKR;ReconnectMsg;petr
S→petr: PKR;StateMsg;1;10;20;honza;petr;80;;7C,2H;honza:1940:60:ACTIVE,petr:1980:20:ACTIVE
S→ostatním: PKR;ReconnectedMsg;petr
S: PKR;YourTurnMsg;petr;40;100;30
```

Chyba a nevalidní data:

```
C: PKR;NicknameMsg;ab
S: PKR;ErrorMsg;3;invalid nickname
C: PKR;ActionMsg;RAISE;60
S: PKR;ErrorMsg;2;message not allowed in this state
```

## 6. Chyby a nevalidní data

### Kódy `ErrorMsg`

| Kód | Význam                                                              | Text (příklad)                      |
| --- | ------------------------------------------------------------------- | ----------------------------------- |
| 1   | neplatný formát zprávy (neznámý název, počet nebo typ argumentů)    | `invalid message format`            |
| 2   | zpráva ve špatném stavu (např. `ActionMsg`, když hráč není na tahu) | `message not allowed in this state` |
| 3   | neplatná nebo obsazená přezdívka                                    | `invalid nickname` / `nickname taken` |
| 4   | místnost neexistuje / je plná / už v ní běží hra                    | `room not found` / `room is full` / `game already running` |
| 5   | server je plný                                                      | `server is full`                    |
| 6   | není co obnovit (`ReconnectMsg` pro hráče, který není ve stavu `DISCONNECTED`) | `nothing to reconnect`   |

**Kód 1 vs. 3/4:** kód 1 znamená, že zpráva nemá správný tvar: neznámý název, špatný počet argumentů nebo argument, který nemá svůj typ (např. `roomId` není `uint`: `abc`, `01`, prázdný). Kódy 3 a 4 znamenají, že tvar je v pořádku, ale hodnota neplatí (nick nesplňuje pravidla nebo je obsazený, místnost neexistuje). Nick se posuzuje vždy jako hodnota, proto i prázdný nebo příliš dlouhý nick dostane kód 3.

### Reakce serveru na nevalidní vstup

| Situace                                                                  | Reakce                                            |
| ------------------------------------------------------------------------ | ------------------------------------------------- |
| řádek nezačíná `PKR;`                                                    | okamžité odpojení                                 |
| více než 512 znaků bez `\n` (od klienta)                                 | okamžité odpojení                                 |
| znak mimo ASCII 0x20–0x7E (kromě `\r\n`)                                 | okamžité odpojení                                 |
| neznámý název, špatný počet nebo typ argumentů                           | `ErrorMsg` 1, počítá se jako nevalidní zpráva     |
| zpráva ve špatném stavu                                                  | `ErrorMsg` 2, počítá se                           |
| hodnota mimo povolený rozsah nebo situace, kterou nelze splnit (neplatný nebo obsazený nick, neexistující nebo plná místnost, není co obnovit) | `ErrorMsg` 3/4/6, počítá se |
| neplatný tah (`CALL` při `toCall=0`, `RAISE` pod `minRaise`, přes stack) | `ActionErrorMsg`, počítá se, hráč zůstává na tahu |
| server je plný                                                           | `ErrorMsg` 5 hned po připojení a zavření spojení  |

**Počítadlo nevalidních zpráv:** server počítá nevalidní zprávy za sebou na jednom spojení. Platná zpráva (kromě `PongMsg`) počítadlo vynuluje. Po třetí nevalidní zprávě za sebou server pošle příslušnou chybu a spojení zavře. Klient může mít vlastní počítadlo stejného typu. Řádky z prvních tří řádků tabulky (cizí data) počítadlem neprochází, vedou k odpojení hned.

## 7. Spojení a výpadky

- Server posílá `PingMsg` každých `DEFAULT_PING_INTERVAL` všem spojením (v každém stavu), klient odpovídá `PongMsg`. Klient také považuje spojení za ztracené, pokud `DEFAULT_SILENCE_TIMEOUT` nepřišla žádná zpráva od serveru.
- Za aktivitu se počítá jakákoli přijatá platná zpráva, nejen `PongMsg`. Po `DEFAULT_SILENCE_TIMEOUT` bez aktivity nebo při pádu TCP spojení server spojení zavře.
- **Mimo hru** (CONNECTED, LOBBY_WAITING, LOBBY_READY) zavření spojení ukončí relaci: hráč je odstraněn z místnosti a lobby, nick se uvolní. Klient se přihlásí znovu. Pokud server ještě drží staré spojení se stejným nickem (do `DEFAULT_SILENCE_TIMEOUT`), odpoví `ErrorMsg` 3 a klient to zkusí později.
- **Ve hře** (IN_GAME) se hráč stává `DISCONNECTED`, ostatní dostanou `DisconnectMsg`. Klient se sám připojí novým TCP spojením a pošle `ReconnectMsg`. Server novému spojení přiřadí hráče podle nicku, pošle `StateMsg` a ostatním `ReconnectedMsg`. Je-li hráč na tahu, následuje `YourTurnMsg` všem s plným časem na tah.
- `ReconnectMsg` je přijata jen pro hráče ve stavu `DISCONNECTED`. Pokud server výpadek ještě nezjistil (až `DEFAULT_SILENCE_TIMEOUT`), odpoví `ErrorMsg` 6. Klient to opakuje každé 2–3 s, každý pokus novým TCP spojením, nejvýše po dobu `DEFAULT_RECONNECT_TIMEOUT`.
- Po `DEFAULT_RECONNECT_TIMEOUT` bez návratu je hráč vyřazen, ostatní dostanou `PlayerRemovedMsg`. Zbude-li jediný hráč, hra končí.
- Na tah má hráč `DEFAULT_TURN_TIMEOUT`. Po vypršení server provede za hráče `CHECK`, je-li možný, jinak `FOLD`, a pošle ostatním příslušnou `PlayerActionMsg`.
- Odpovědi na požadavky a události jsou doručovány v pořadí vzniku (TCP). Klient může odeslat další požadavek před přijetím odpovědi.

## 8. Co se z diagramu nedá vyčíst

1. **Úrovně stavů.** Diagram je pohled jednoho hráče. Stavy `HAND_*` a `GAME_*` jsou pod-stavy hráče uvnitř `IN_GAME`. Průběh ruky (preflop, flop, turn, river, showdown) není stav diagramu, řídí ho server.
2. **Atribut místnosti.** Ve stavu `LOBBY_WAITING` hráč buď v místnosti je, nebo není. `JoinMsg` je platná jen bez místnosti, `LeaveMsg` a `ReadyMsg` jen v místnosti. Po `GameEndedMsg` a po `ForcedQuitMsg` je hráč v `LOBBY_WAITING` bez místnosti.
3. **Potvrzení.** Každý požadavek má odpověď podle tabulky v sekci 3. V diagramu jsou požadavky potvrzované `AckMsg` označené ★ a `NicknameMsg` (potvrzení `NicknameOkMsg`) ◆, viz legenda diagramu.
4. **Zprávy, které stav nemění**, jsou v diagramu jako interní přechody (text uvnitř stavu, bez šipky): `RoomInfoMsg` (v `LOBBY_WAITING` v místnosti a v `LOBBY_READY`), `PlayerActionMsg`, `BoardMsg` a `YourTurnMsg` na cizí nick (v `HAND_WAITING`, `HAND_FOLDED` a `GAME_LOST`). `DisconnectMsg`, `ReconnectedMsg`, `PlayerRemovedMsg` platí ve všech stavech `IN_GAME` a jsou v poznámce u `IN_GAME`. `PingMsg`/`PongMsg` (všude) v diagramu nejsou.
5. **`RoomInfoMsg`** se posílá všem členům místnosti po každé změně (vstup, odchod, `ReadyMsg`, `ReadyCancelMsg`). Vstupující hráč ji dostane hned po `AckMsg`.
6. **Začátek ruky.** Po `GameStartMsg` a `NewHandMsg` následují `PlayerActionMsg` pro `SB` a `BB`, potom `YourTurnMsg`. Hráč zůstává v `HAND_WAITING`, dokud nepřijde `YourTurnMsg` na jeho nick.
7. **Konec ruky.** `HandEndMsg` se posílá vždy, i když ruka skončila tím, že všichni ostatní složili, odešli nebo byli vyřazeni (`showdown=0`). `GameEndMsg` tedy vždy následuje po `HandEndMsg`. Po `HandEndMsg` následuje po pauze buď `NewHandMsg`, nebo `GameEndMsg`.
8. **All-in a vyřazení.** Hráč s all-in zůstává v `HAND_WAITING` do konce ruky. Hráč, který po `HandEndMsg` nemá žetony, dostane `BustedMsg`, přejde do `GAME_LOST` a další ruky sleduje jako divák (`NewHandMsg` bez karet). `BustedMsg` se posílá jen tehdy, když hra pokračuje, tedy když zbývají alespoň dva hráči se žetony. Ukončí-li vyřazení hru, přijde `GameEndMsg` jako obvykle.
9. **Divák ve `GAME_LOST`.** Vyřazený hráč dál dostává zprávy z místnosti (`PlayerActionMsg`, `BoardMsg`, `HandEndMsg`, `GameEndMsg` ...), které stav nemění. Do lobby se vrací zprávou `GameEndedMsg` na konci hry, nebo dřív přes `ForcedQuitMsg`.
10. **Reconnect.** Hráč, který se vrací, je na straně serveru nové spojení ve stavu `CONNECTED`. Po `StateMsg` se klient ocitne v pod-stavu podle `stav` svého nicku a `pot`: `OUT` → `GAME_LOST`; jinak `pot = 0` → `HAND_FINISH` (reconnect v pauze mezi rukama, další přijde `NewHandMsg`, `BustedMsg` nebo `GameEndMsg`); `FOLDED` → `HAND_FOLDED`; ostatní → `HAND_WAITING`. Je-li na tahu, přijde `YourTurnMsg`. Během ruky je `pot` vždy větší než 0 (blindy). Vlastnosti místnosti, které si klient po svém pádu nepamatuje, nese `StateMsg` (`roomId`, `sb`, `bb`).
11. **Vlastní stav `DISCONNECTED`.** Hráč v něm nemá žádné TCP spojení. Klient obnovuje spojení sám, uživatel nezasahuje.
12. **Výpadek mimo hru** nemá obnovu: relace končí a klient se přihlašuje znovu.
13. **Časovače** (`Ping`, ticho, tah, reconnect; viz sekce 1) jsou řízeny serverem. Klient je neodesílá.

### Poznámka k úplnosti diagramu

Všechny stavy z `protocol.md` jsou v `state_machine.puml` obsažené. `AckMsg` a `NicknameOkMsg` jsou v diagramu jako značky u potvrzovaných požadavků (legenda). V diagramu chybí jen `PingMsg` a `PongMsg`. Platí ve všech stavech a stav nemění (sekce 7 a bod 4 výše).
