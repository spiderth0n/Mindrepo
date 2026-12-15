# Review checklist

- Does the code do what the description says? Are edge cases handled (empty, null, huge, unicode)?
- Are errors handled and surfaced, never silently swallowed?
- Any secrets, injection risks, unsafe file paths or missing authorization checks?
- Are there tests for new behaviour and for the bug being fixed?
- Is naming clear, and is there dead code or needless duplication?
- Does it change public APIs, migrations or config that need a note in the changelog?
