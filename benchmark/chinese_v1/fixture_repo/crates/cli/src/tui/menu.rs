//! TUI menu state.

pub struct CompletionMenu {
    items: Vec<String>,
    selected: usize,
}

impl CompletionMenu {
    pub fn move_down(&mut self) {
        self.selected += 1;
    }

    pub fn selected(&self) -> Option<&str> {
        self.items.get(self.selected).map(|s| s.as_str())
    }
}
