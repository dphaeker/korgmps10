"""What the editor does, one mixin class per job. App (gui/app.py) inherits
them all, so every controller reaches the bank, the history and the window
through ``self``. Each edit goes through ``self.commit()`` (history.py), which
records it as one undoable step (command pattern, utilities/mps10_undo.py).
"""
