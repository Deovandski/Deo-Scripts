extends Node
## Capture script template for Capture-GodotScreens.py (Godot 4).
##
## Copy this file, then edit the parts marked CHANGE THIS. Capture-GodotScreens.py
## copies it into the project as res://_capture_screens.gd, opens the game with it,
## and passes the output folder as the first user argument. Each _shot() opens one
## scene, waits for it to settle, and saves <name>.png.
##
## Writing one for an OLD commit: open that commit's code and use the scene paths,
## autoloads and save fields that existed then (today's may not). Keep one script
## per commit, named after it (for example pr124.gd), so the pictures can be taken
## again later.

## Window size in pixels. CHANGE THIS to your game's size (here a 180 x 320 pixel-art
## game at 2x). Leave the stretch settings to project.godot.
const SIZE := Vector2i(402, 852)

var _out := "user://capture_screens"


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if not args.is_empty():
		_out = args[0]
	DirAccess.make_dir_recursive_absolute(_out)
	get_window().size = SIZE
	await get_tree().process_frame

	# CHANGE THIS: set up a made-up state so the screens aren't empty. Point the
	# save at a throwaway path first, so a real save is never touched. Example:
	#   var sm := get_node("/root/SaveManager")
	#   sm.save_path = "user://capture_save.json"
	#   sm.data = sm.default_data()
	#   sm.data.coins = 182

	# CHANGE THIS: one line per picture: name, scene, and optionally a setup
	# function (called once the scene is in) and how many frames to wait after it.
	await _shot("home", "res://scenes/main.tscn")
	# await _shot("map", "res://scenes/map.tscn", func(s): s.select("Town"))
	# await _shot("fight", "res://scenes/fight.tscn", func(s): _touch(Vector2(200, 600)), 90)
	get_tree().quit()


## Holds a finger down at a window position (for screens that start on a touch).
func _touch(at: Vector2) -> void:
	var t := InputEventScreenTouch.new()
	t.index = 0
	t.position = at
	t.pressed = true
	Input.parse_input_event(t)


func _shot(name: String, scene: String, setup := Callable(), frames := 20) -> void:
	var s: Node = load(scene).instantiate()
	get_tree().root.add_child(s)
	get_tree().current_scene = s
	for i in 10:
		await get_tree().process_frame
	if setup.is_valid():
		setup.call(s)
	for i in frames:
		await get_tree().process_frame
	await RenderingServer.frame_post_draw
	get_tree().root.get_texture().get_image().save_png(_out.path_join(name + ".png"))
	print("SCREEN ", name)
	if is_instance_valid(s):   # a scene may have moved on by itself
		s.queue_free()
	await get_tree().process_frame
