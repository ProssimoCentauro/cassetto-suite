"""Small games of different kinds, made in a folder, for the connector tests and the black-box QA. None of them is
The Going Boat's framework except make_scenerouter_game (tests/conftest.py's make_godot_game is the same game)."""
from __future__ import annotations

from pathlib import Path


def _w(root: Path, rel: str, text: str) -> None:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def make_generic_2d(root: Path) -> Path:
    """An ordinary Godot 4 platformer: a menu, two levels, a pause screen piece, a coin piece. Scene changes with
    change_scene_to_file and a const preload; one computed scene change Plastico can't follow; one from an autoload."""
    _w(root, "project.godot", 'config_version=5\n\n[application]\n\nconfig/name="Platformer"\nrun/main_scene="uid://menu123"\n'
       'config/features=PackedStringArray("4.4")\n\n[autoload]\n\nGame="*res://autoload/game.gd"\n')
    _w(root, "autoload/game.gd", 'extends Node\nfunc game_over():\n\tget_tree().change_scene_to_file("res://ui/menu.tscn")\n')
    _w(root, "ui/menu.tscn", '[gd_scene format=3 uid="uid://menu123"]\n\n[ext_resource type="Script" path="res://ui/menu.gd" id="1"]\n\n'
       '[node name="Menu" type="Control"]\nscript = ExtResource("1")\n')
    _w(root, "ui/menu.gd", 'extends Control\nfunc _on_play():\n\tget_tree().change_scene_to_file("res://levels/level_1.tscn")\n')
    _w(root, "levels/level_1.tscn", '[gd_scene format=3]\n\n[ext_resource type="Script" path="res://levels/level_1.gd" id="1"]\n'
       '[ext_resource type="PackedScene" path="res://pieces/coin.tscn" id="2"]\n\n'
       '[node name="Level1" type="Node2D"]\nscript = ExtResource("1")\n\n[node name="Coin" parent="." instance=ExtResource("2")]\n')
    _w(root, "levels/level_1.gd", 'extends Node2D\nconst NEXT := preload("res://levels/level_2.tscn")\n'
       'func win():\n\tget_tree().change_scene_to_packed(NEXT)\n'
       'func secret(n):\n\tget_tree().change_scene_to_file("res://levels/level_%d.tscn" % n)\n')
    _w(root, "levels/level_2.tscn", '[gd_scene format=3]\n\n[node name="Level2" type="Node2D"]\n')
    _w(root, "pieces/coin.tscn", '[gd_scene format=3]\n\n[node name="Coin" type="Area2D"]\n')
    _w(root, "addons/thing/plugin_scene.tscn", '[gd_scene format=3]\n\n[node name="Plugin" type="Node"]\n')
    return root


def make_generic_3d(root: Path) -> Path:
    """A 3D game whose rooms are joined by a Door piece with an exported PackedScene, set in each room; one
    character instanced from characters/."""
    _w(root, "project.godot", 'config_version=5\n\n[application]\n\nconfig/name="Dungeon 3D"\nrun/main_scene="res://rooms/hall.tscn"\n')
    _w(root, "pieces/door.gd", 'extends Area3D\n@export var next_scene: PackedScene\nfunc _on_body_entered(_b):\n'
       '\tget_tree().change_scene_to_packed(next_scene)\n')
    _w(root, "pieces/door.tscn", '[gd_scene format=3]\n\n[ext_resource type="Script" path="res://pieces/door.gd" id="1"]\n\n'
       '[node name="Door" type="Area3D"]\nscript = ExtResource("1")\n')
    _w(root, "characters/guard.tscn", '[gd_scene format=3]\n\n[node name="Guard" type="CharacterBody3D"]\n')
    for name, to, extra in (("hall", "crypt", True), ("crypt", "hall", False)):
        _w(root, f"rooms/{name}.tscn",
           '[gd_scene format=3]\n\n[ext_resource type="PackedScene" path="res://pieces/door.tscn" id="1_d"]\n'
           f'[ext_resource type="PackedScene" path="res://rooms/{to}.tscn" id="2_t"]\n'
           + ('[ext_resource type="PackedScene" path="res://characters/guard.tscn" id="3_g"]\n' if extra else '')
           + f'\n[node name="{name.title()}" type="Node3D"]\n\n[node name="DoorTo{to.title()}" parent="." instance=ExtResource("1_d")]\n'
           'next_scene = ExtResource("2_t")\n'
           + ('\n[node name="Guard" parent="." instance=ExtResource("3_g")]\n' if extra else ''))
    return root


def make_godot3(root: Path) -> Path:
    _w(root, "project.godot", 'config_version=4\n\n[application]\n\nconfig/name="Old Game"\nrun/main_scene="res://Main.tscn"\n')
    _w(root, "Main.tscn", '[gd_scene load_steps=2 format=2]\n\n[ext_resource path="res://Main.gd" type="Script" id=1]\n\n'
       '[node name="Main" type="Node2D"]\nscript = ExtResource( 1 )\n')
    _w(root, "Main.gd", 'extends Node2D\nfunc _ready():\n\tget_tree().change_scene("res://World.tscn")\n')
    _w(root, "World.tscn", '[gd_scene format=2]\n\n[node name="World" type="Spatial"]\n')
    return root


def make_custom_framework(root: Path) -> Path:
    """A home-made framework: rooms in maps/<id>/room.tscn, a Portal node (portal.gd) whose `to` names a room id,
    World.travel("id") in code, Story.CHAPTERS as the states, a template room."""
    _w(root, "project.godot", 'config_version=5\n\n[application]\n\nconfig/name="Città Vecchia"\nrun/main_scene="res://maps/piazza/room.tscn"\n\n'
       '[autoload]\n\nWorld="*res://engine/world.gd"\nStory="*res://engine/story.gd"\n')
    _w(root, "engine/world.gd", 'extends Node\nfunc travel(id: String):\n\tget_tree().change_scene_to_file("res://maps/%s/room.tscn" % id)\n')
    _w(root, "engine/story.gd", 'extends Node\nconst CHAPTERS := ["prologue", "storm", "dawn"]\nfunc set_flag(f):\n\tpass\n')
    _w(root, "engine/portal.gd", 'extends Area2D\n@export var to := ""\n')
    _w(root, "engine/templates/room_template.tscn",
       '[gd_scene format=3 uid="uid://tmpl1"]\n\n[node name="RoomTemplate" type="Node2D"]\n\n[node name="Portals" type="Node2D" parent="."]\n')
    for rid, to in (("piazza", "caffe"), ("caffe", "piazza")):
        _w(root, f"maps/{rid}/room.tscn",
           '[gd_scene format=3]\n\n[ext_resource type="Script" path="res://engine/portal.gd" id="1_p"]\n'
           f'[ext_resource type="Script" path="res://maps/{rid}/room.gd" id="2_r"]\n\n'
           f'[node name="Room" type="Node2D"]\nscript = ExtResource("2_r")\n\n[node name="Portals" type="Node2D" parent="."]\n\n'
           f'[node name="To{to.title()}" type="Area2D" parent="Portals"]\nscript = ExtResource("1_p")\nto = "{to}"\n')
        _w(root, f"maps/{rid}/room.gd", 'extends Node2D\n' + ('func _on_bell():\n\tWorld.travel("campanile")\n\tStory.set_flag("rang_bell")\n' if rid == "piazza" else ''))
    _w(root, "maps/campanile/room.tscn", '[gd_scene format=3]\n\n[node name="Room" type="Node2D"]\n\n[node name="Portals" type="Node2D" parent="."]\n')
    _w(root, "npcs/nonna/nonna.tscn", '[gd_scene format=3]\n\n[node name="Nonna" type="Sprite2D"]\n')
    _w(root, "items/key.tres", '[gd_resource type="Resource" format=3]\n\n[resource]\nitem_id = "bell_key"\n')
    return root


CUSTOM_MAPPING = {"scenes": ["res://maps/*/room.tscn"], "scene_id": "folder", "exit_node": {"script": "res://engine/portal.gd"},
                  "exit_property": "to", "target_is": "id", "change_call": "World.travel(", "exit_parent": "Portals",
                  "template": "res://engine/templates/room_template.tscn", "new_scene": "res://maps/{id}/room.tscn",
                  "states": {"from": "const", "file": "res://engine/story.gd", "name": "CHAPTERS"},
                  "characters": ["res://npcs/*/"], "items": {"glob": "res://items/*.tres", "id_property": "item_id"},
                  "flag_call": "Story.set_flag("}


def make_popochiu(root: Path) -> Path:
    """A Popochiu 2 game: two rooms joined by a hotspot each (R.goto_room), a character placed in one, an item."""
    _w(root, "project.godot", 'config_version=5\n\n[application]\n\nconfig/name="Popo Quest"\nrun/main_scene="res://game/rooms/house/room_house.tscn"\n\n'
       '[autoload]\n\nE="*res://addons/popochiu/engine/popochiu.gd"\nR="*res://game/autoloads/r.gd"\n')
    _w(root, "addons/popochiu/plugin.cfg", '[plugin]\n\nname="Popochiu"\nversion="2.2.1"\nscript="popochiu_plugin.gd"\n')
    _w(root, "game/autoloads/r.gd", "extends Node\n")
    _w(root, "game/popochiu_data.cfg", '[rooms]\n\nHouse="res://game/rooms/house/room_house.tres"\nGarden="res://game/rooms/garden/room_garden.tres"\n\n'
       '[characters]\n\nGoddiu="res://game/characters/goddiu/character_goddiu.tres"\nPopsy="res://game/characters/popsy/character_popsy.tres"\n\n'
       '[inventory_items]\n\nKey="res://game/inventory_items/key/inventory_item_key.tres"\n')
    _w(root, "game/popochiu_globals.gd", "extends Node\nvar door_open := false\nvar score := 0\n")
    for snake_, name, to, player in (("house", "House", "Garden", "true"), ("garden", "Garden", "House", "false")):
        _w(root, f"game/rooms/{snake_}/room_{snake_}.tscn",
           f'[gd_scene format=3]\n\n' + ('[ext_resource type="PackedScene" path="res://game/characters/popsy/character_popsy.tscn" id="3_c"]\n\n' if snake_ == "house" else "")
           + f'[node name="Room{name}" type="Node2D"]\nscript_name = "{name}"\nhas_player = {player}\n\n[node name="Hotspots" type="Node2D" parent="."]\n'
           + ('\n[node name="Characters" type="Node2D" parent="."]\n\n[node name="CharacterPopsy" parent="Characters" instance=ExtResource("3_c")]\n' if snake_ == "house" else ""))
        _w(root, f"game/rooms/{snake_}/room_{snake_}.gd", "@tool\nextends PopochiuRoom\n")
        _w(root, f"game/rooms/{snake_}/hotspots/door/hotspot_door.gd",
           f'@tool\nextends PopochiuHotspot\nfunc _on_click() -> void:\n\tR.goto_room("{to}")\n')
    _w(root, "game/characters/popsy/character_popsy.tscn", '[gd_scene format=3]\n\n[node name="CharacterPopsy" type="Area2D"]\n')
    _w(root, "game/characters/goddiu/character_goddiu.tscn", '[gd_scene format=3]\n\n[node name="CharacterGoddiu" type="Area2D"]\n')
    return root


def files_of(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
