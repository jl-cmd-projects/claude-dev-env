# Handoff language

The handoff has two readers, so it has two registers.

## The top, for me

- Write the top in plain words. A 12 year old should be able to read it and understand it.
- Use no jargon in its sentences or in the flowchart labels.

## The fold, for the next session

- Before you write the fold, classify the exact discipline the work belongs to, such as CI and build engineering, database performance, typography, or tax accounting. Start The goal with one line: `Discipline:` and that field.
- Write the fold for an expert in that discipline, in its canonical practitioner terms. Keep the jargon of other fields out.
- State each constraint as the quality invariant that discipline names.
- Name each thing that broke, and each weakness in how a number was measured, by the failure mode that discipline names.
- Name each thing by its own name: the exact identifier, API name, field name, repository path, error string, or the standard name of the method or measure.
- Quote each line a tool printed whole, exactly as printed, in backticks: an error string, a log line, a result line. Put the expert terms beside the quoted line.
- Leave a term of art as it is. Add no paraphrase of it and no definition an expert knows.
- Give each measurement with its unit, sample size and what it measured. Label deadlines, estimates and suggested targets separately.
