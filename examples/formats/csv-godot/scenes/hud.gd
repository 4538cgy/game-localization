extends Control
# tr() keys in comments such as tr("NOT_A_KEY") are ignored.
func found(item: String) -> void:
	$Label.text = tr("DIG_FOUND") % item
	$Depth.text = tr("DIG_DEPTH").format({"m": 12})
	$Hint.text = "Mind the gap below!"
