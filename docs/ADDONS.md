# Add-ons for the Wartales Character Editor

The editor reads the game data the same way the game does: `res.pak`, then `res1.pak`, `res2.pak`… on top.
So a mod that ships its data as a `resN.pak` in the game folder is already seen by the editor:
its classes, traits, skills, items and texts show up with no add-on at all.

An add-on is for what the data alone cannot tell the editor. It is a plain JSON file. Nothing in it runs code.

## Where

Put the `.json` file in the `addons` folder next to the editor (`WartalesCharacterEditor.exe`).
The editor lists the add-ons it loaded when it starts (language add-ons show as flags instead). A broken file is
reported and skipped.

## Format

```json
{
  "name": "My Mod",
  "version": "1.0",
  "author": "your name",

  "paks": ["MyMod/data.pak"],

  "names": {
    "trait": {"MyTrait": "Iron Will"},
    "skill": {"MySkill": "Shield Bash"}
  },

  "notes": {
    "skill": {"MySkill": "Only works with a shield equipped."},
    "trait": {"MyTrait": "Given by the My Mod quest; adding it by hand skips the quest reward."}
  },

  "hide": {
    "traits": ["MyDebugTrait"],
    "items": ["MyTestSword"],
    "skills": [],
    "statuses": [],
    "classes": []
  },

  "item_classes": {"MyGunType": "st.item.Weapon"}
}
```

Every key except `name` is optional.

| Key | What it does |
|---|---|
| `name`, `version`, `author` | Shown in the editor. `name` is required. |
| `paks` | Extra pak files, relative to the game folder, read on top of `res.pak` and the `resN.pak` files (last one wins). Use it when the mod keeps its pak somewhere else or under another name. |
| `names` | Display names for ids that have no translation in the game's language files. Sheets: `trait`, `skill`, `status`, `item`, `unitClass`, `groupType`. |
| `notes` | A line shown on the info card of a trait, skill or item. Use it for warnings: things that break, quest items, requirements. |
| `hide` | Ids left out of the "Add" lists (test or internal entries). Units that already have them still show them. |
| `item_classes` | For a new item type: which save class a new item of that type uses. One of `st.Item` (stacks), `st.item.Weapon`, `st.item.Armor`, `st.item.Helmet`, `st.item.Consumable`, `st.item.Tool`. Without it the editor follows the type's parent chain, like vanilla. |

## Languages

Each language of the editor is an add-on too: `lang_en.json` (English) and `lang_pt-BR.json` (Brazilian Portuguese)
come with the editor, each with its flag picture next to it. The flag buttons at the top right switch both the
editor's own texts and the game texts (names, descriptions), which come from the game's own language files.

To add a language, copy `lang_en.json`, the standard file with every text of the editor, to `lang_<code>.json`
in the same folder, and change it:

```json
{
  "name": "Deutsch",
  "version": "1.0",
  "author": "your name",
  "language": {"code": "de", "name": "Deutsch", "game_language": "de", "flag": "lang_de.svg"},
  "texts": {
    "Save": "Speichern",
    "%s units": "%s Einheiten"
  }
}
```

| Key | What it does |
|---|---|
| `language.code` | The language's code; one add-on per code (the first file by name wins). |
| `language.name` | Shown when the mouse is over the flag. |
| `language.game_language` | Which of the game's languages the game texts use: `de`, `en`, `es`, `fr`, `ko`, `pl`, `pt-BR`, `ru` or `zh`. |
| `language.flag` | A picture (SVG or PNG, about 3:2) in the `addons` folder. Without it the button shows the code. |
| `texts` | The editor's English text on the left, the translation on the right. |

Rules for `texts`:
- Keep every `%s` and `%d`, in the same order: the editor puts a name or a number there.
- Keep HTML tags such as `<b>…</b>` around the same words. Only `<b>`, `</b>` and `<br>` are allowed: any other `<`
  is shown as a plain character (a language add-on can never add code or elements to the editor).
- Game terms inside the editor's texts (Armor, Pattern, Seal, Banner…) should use the names the game itself shows
  in that language, so the two read the same.
- A text that is missing or empty is shown in English, so a partial translation works.
- When a new version of the editor adds texts, compare your file with the new `lang_en.json`.

The editor remembers the last language chosen (in `cache/settings.json`).

## Conflicts

Mods for Wartales often conflict. Add-ons do not: they only add names, notes and hidden entries, and later files
(by file name order) win for the same id. If two mods change the same game data, the game itself decides which
one wins (the highest `resN.pak`), and the editor shows what the game will use.

## Testing your add-on

1. Put the file in `addons`.
2. Start the editor and open a save.
3. Check the names in the Traits / Class and skills / Inventory pickers, and the notes on the info cards.

The editor never writes anything about add-ons into the save.
