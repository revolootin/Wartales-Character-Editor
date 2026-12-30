# Wartales Character Editor

*Your troop, tailored.*

All my mods and tools are free, and always will be. If you fancy buying me a coffee, you are most welcome at
[my Ko-fi page](https://ko-fi.com/revolootin).

![The editor](docs/images/companions.png)

A friendly save editor for [Wartales](https://store.steampowered.com/app/1527950/Wartales/), by Revolootin. Perhaps your
best archer was born with the traits of a turnip. Perhaps you simply believe that a bear would make a fine colleague.
This editor opens your save, lets you put matters right, and closes the door quietly behind it.

## What's new in 1.2

- **More options to edit companions, Ponies and Horses:** choose the class, name, level and looks of a unit you generate, or the coat of a Pony or a Horse; tattoos and war paint too.
- **Ranks and the Horseman class:** edit the rank of a unit, and add or remove the Horseman class.
- **Equipment:** see what each unit wears, and send a piece to the party chest.
- **Oils, armour layers and Seals:** add them to the pieces in the party chest.
- **Happiness and Wanted:** edit the first, clear the second.
- **Support info:** one click gathers what I need to help you.

The full list is in the [release notes](../../releases).

## What you can edit

- **Companions:** name, title, rank, origin, level, attributes, wages, profession, status, traits, relationships, class,
  skills, the Horseman class, equipment and appearance, with a live 3D preview.
- **Resources:** Krowns, Influence, Happiness, Valour Points, Wanted, the party chest and the camp banner, including an
  icon made from your own picture.
- **Recruit:** people and animals from the map, the taverns, the stables or the estate, or new ones made by the rules of
  the game.

| Class and skills | Appearance |
|---|---|
| ![Class and skills](docs/images/skills.png) | ![Appearance](docs/images/appearance.png) |

## Installing

You need Windows 10 or 11 (64-bit), Wartales, and the Microsoft Edge WebView2 Runtime, which Windows 11 and most
Windows 10 computers already have.

1. Download the zip from [Releases](../../releases/latest).
2. Take the `WartalesCharacterEditor` folder out of it and put it wherever you like, except in Program Files.
3. Open `WartalesCharacterEditor.exe`. It finds the game through Steam, or asks you for the folder.

The program is not digitally signed, so Windows may introduce it with some suspicion: choose **More info** and then
**Run anyway**. The code is here for anyone who would rather check first.

## Using it

Close Wartales, pick your save, edit, press **Save**, and open the game. The `README.txt` in the zip has the details,
the cautions and how to go back to a backup.

- Every save is copied before it is changed, and checked as a whole before anything is written.
- Save stays off while the game is open.
- It is made for the current version of Wartales. Updates of the game are free, so please play the latest one.
- **Support info** gathers the versions and the last error in a text without names, ready to paste into an
  [issue](../../issues).
- Read the warnings: the editor lets you do things the game never would.
- It works offline and sends nothing anywhere.
- It includes no file from the game. Names, texts and pictures are read from your own installation.

## Mods

Mods installed as `res1.pak`, `res2.pak`… are read automatically, and their content is marked MOD. **Remove modded
content** cleans a save before you uninstall a mod. To support your own mod, or to add a language, see
[docs/ADDONS.md](docs/ADDONS.md).

## Building it yourself

With Python 3.14 on Windows:

```
pip install -r requirements.txt
python build.py
```

The program is written to `dist`.

## Licence

[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): share it and adapt it as you please, as long as you give credit to Revolootin with a link to this
page, do not make money from it, and publish your version under the same licence. See [LICENSE](LICENSE).

## Credits

By Revolootin, made with the assistance of AI tools: Claude (Anthropic) wrote most of the code. The 3D preview uses
[three.js](https://threejs.org) (MIT).

Wartales belongs to Shiro Games. This is an unofficial, non-commercial fan project, neither made nor endorsed by them.
