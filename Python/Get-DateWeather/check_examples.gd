extends SceneTree
## Checks date_weather.gd against the worked examples, in a Godot project or in this folder:
##   godot --headless --script check_examples.gd -- example-weather.json examples.json


func _init() -> void:
	var files := OS.get_cmdline_user_args()
	var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(files[0]))
	var examples: Array = JSON.parse_string(FileAccess.get_file_as_string(files[1])).examples
	var weather = load(get_script().resource_path.get_base_dir().path_join("date_weather.gd")).new(data)
	var wrong := 0
	for q: Array in examples:
		var w: Dictionary = weather.at(int(q[0]), int(q[1]), float(q[2]), float(q[3]), weather.climate(q[4]))
		if w.kind != q[5] or absf(w.temp - q[6]) > 0.000001 or absf(w.humidity - q[7]) > 0.000001 or absf(w.wet - q[8]) > 0.000001 or w.fog != q[9]:
			wrong += 1
			printerr("day %d, slot %d, %s: %s, and the example says %s" % [q[0], q[1], q[4], w, q])
	print("%d of %d examples come out the same" % [examples.size() - wrong, examples.size()])
	quit(1 if wrong else 0)
