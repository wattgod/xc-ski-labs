# Prep kit data

One file per race: `prep-kit-data/{slug}.json`, where `{slug}` is an existing
`race-data/{slug}.json`. Every race fact in a kit comes from the organizer's own
website, with the exact words quoted. Shape: `_schema.json`.

- `slug`, `edition` (race year, e.g. `"2027"`), `checked` (date the kit was last checked).
- `sources`: pages the facts come from. `id` (whole number), `url`, `title`, `fetched` (date).
- `partner_domains` (optional): other sites the organizer sends racers to, such as
  the timing company, each with a `reason`.
- `facts`: `id` (e.g. `"f1"`), `statement`, `value`, `source` (a source id) and
  `quote` (the page's own words).
- `sections`: `course`, `pacing`, `waves`, `fueling`, `wax`, `training_hours`. Each has
  `items` (`heading`, `text`, `facts`: the fact ids it rests on) and/or
  `not_published`: one sentence saying the organizer does not publish this.

## Rules

1. The slug matches the filename and a race profile. All six sections are there;
   each has at least one item or a `not_published` sentence.
2. Source ids are unique whole numbers. Every url is `https://` and on the race's
   own site (same domain as `vitals.website` in its race profile) or on a domain in
   `partner_domains`, which needs a reason.
3. Every fact has a unique id, a real source id, a quote and a value, and the value
   appears word for word in the quote.
4. Every fact id an item lists exists.
5. Every number in an item's heading or text appears in the value or quote of a
   fact that item lists. Not checked: `training_hours` items, and `fueling` items
   marked `"coaching_numbers": true` (our coaching advice, not the race's facts).
   `coaching_numbers` is allowed only in `fueling`.
6. Dates are `YYYY-MM-DD`; `edition` is a 4-digit year.
7. No keys starting with `_`.

## Commands

    python scripts/prep_kit_data.py                    # check every kit against the rules
    python -m pytest tests/test_prep_kit_data.py -q    # same, as tests
    python scripts/verify_kit_sources.py [--slug X]    # fetch the sources; is each value still there?
