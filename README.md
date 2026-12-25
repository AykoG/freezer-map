# Freezer Map

Lokale diepvriesinventaris voor Home Assistant, met een eigen Lovelace-kaart. Drie diepvriesvakken en een koelkastvakje, barcodes scannen via de Home Assistant-app, en geen externe pakketten.

## Installeren

1. Voeg in HACS `https://github.com/AykoG/freezer-map` toe als aangepaste repository van het type **Integratie** en download **Freezer Map**. Zonder HACS: kopieer `custom_components/freezer_map` naar `config/custom_components/freezer_map`.
2. Herstart Home Assistant.
3. Ga naar **Instellingen > Apparaten en diensten > Integratie toevoegen** en kies **Freezer Map**.
4. Herlaad de browser of de app en voeg de kaart toe aan een dashboard:

```yaml
type: custom:freezer-map-card
title: Diepvries # optioneel
```

De kaart laadt vanzelf; een Lovelace-resource toevoegen is niet nodig. Zie je "Configuratiefout" vlak na een herstart, herlaad dan de pagina zodra Home Assistant volledig is opgestart.

Getest met Home Assistant 2026.12.3 en 2026.10.4.

## Gebruik

- **Insteken:** scan, kijk de gegevens na, kies een vak en bewaar.
- **Uithalen:** scan, en er gaat meteen één portie af van het item met de vroegste datum.
- **Aantal:** kies per item porties, stuks, g, kg, ml of l. Haal je iets op gewicht of volume uit via een scan, dan vraagt de kaart hoeveel.
- **-1 / +1:** wijzigt met 1 portie of stuk, 100 g of ml, of 0,5 kg of l. Bij 0 verdwijnt het item. Je kunt dat 8 seconden lang ongedaan maken.
- **Inventaris:** toont eerst wat je best snel opeet, dan de rest en ten slotte wat geen datum heeft.
- **Datum:** wordt rood vanaf 7 dagen voor de houdbaarheidsdatum, in een vak en in de inventaris.
- **Vakken instellen:** beheerders wijzigen namen en capaciteit via het tandwiel.

Bezetting = som van aantal × grootte (klein 1, medium 2, groot 4) ÷ capaciteit van het vak. Bij gewicht of volume telt elke 250 g of 250 ml als 1, en speelt de grootte geen rol.

## Barcodes

Een product wordt in deze volgorde gezocht:

1. Je eigen naam en grootte voor die barcode.
2. De lokale cache (gevonden: 90 dagen, onbekend: 7 dagen).
3. [Open Food Facts](https://world.openfoodfacts.org) (gegevens onder ODbL). Alleen de barcode wordt verstuurd.
4. Zelf invullen. Dat wordt onthouden.

Winkelcodes van 13 cijfers die met 2 beginnen, zoals op afgewogen producten, worden nooit online opgezocht.

De camerascan werkt alleen in de Home Assistant-app. In een browser typ je de barcode in. Home Assistant heeft geen officiële scanner-API voor custom kaarten: de kaart onderschept `window.externalBus` zolang de scanner open is. Werkt scannen na een update niet meer, kijk dan eerst naar `scanBarcode` in `freezer-map-card.js`.

## Gegevens

Alles staat in `config/.storage/freezer_map` en gaat mee in je Home Assistant-back-up. Dat bestand blijft staan als je de integratie verwijdert. Iedere ingelogde gebruiker kan de inventaris lezen en aanpassen.

## Tests

Vereist Python 3.14.

```bash
pip install -r requirements_test.txt
pytest
```

De testomgeving heeft ook de `requirements` uit de manifests van de Home Assistant-onderdelen `frontend` en `bluetooth` nodig.
