# Custom music (optional)

By default every video gets its own synthesized, royalty-free soundtrack
(see `funmathics/synth.py`), so no Content ID claims are possible.

To use your own tracks instead, drop `.mp3` / `.wav` / `.m4a` files here.
Each lesson picks one by its `music.seed` (seed modulo number of tracks), loops
or trims it to the video length and ducks it under the narration. Only use
tracks you have the rights to (e.g. the YouTube Audio Library).
