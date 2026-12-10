# Tech Summit demo deck

From the repository root, regenerate [the editable PowerPoint deck](techsummit-demo.pptx) and verify it matches the generator:

```sh
python -m venv docs/.venv
. docs/.venv/bin/activate
python -m pip install python-pptx==1.0.2
python docs/build_slides.py
python -m unittest discover -s docs
```

You can also run the script from another directory by passing its path. It always writes the deck next to the script.
