/// Names of the Notes page that only the screen reader says, never painted:
/// the one-word rule does not count them (repo-contract.toml).
library;

/// The page's controls.
const spoken = <String, String>{
  'search': 'search all notes',
  'filters': 'filters',
  'reset': 'reset the filters',
  'repo': 'repository',
  'priority': 'priority',
  'mine': 'only what I wrote',
  'all': 'any priority',
  'copy': 'copy the note',
  'status': 'status of the note',
  'into': 'open the note that took this one in',
  'retry': 'read the notes again',
};
