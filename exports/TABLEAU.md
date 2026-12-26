# Building the dashboard in Tableau Public

A step-by-step guide to one dashboard, six charts, for someone opening Tableau
Public for the first time. About two sittings.

## Before you start

1. Make the files, from the repo root: `python3 export_bi.py`. They land in
   `exports/`.
2. **Tableau Public can't save to your computer.** It saves only to your public
   profile on the web, so publish early and often (step 8), and keep publishing
   to the same name.
3. Everything you publish is public, data included. That's fine here: it's all
   public government data, already in the site's download.

**Words you'll meet:** a *sheet* is one chart. A *dashboard* puts sheets on one
page. *Dimensions* (blue) are categories, *measures* (green) are numbers. You
build a chart by dragging fields onto *Columns* (across), *Rows* (down) and the
*Marks* card (colour, size, label).

## 1. Connect the data

1. Open Tableau Public. Under **Connect**, choose **Text file** and open
   `exports/city_daily.csv`.
2. Add the other files as separate sources: **Data → New Data Source → Text
   file**, once for each of:
   `finding_weather_excess.csv`, `stations.csv`, `finding_alert_rules.csv`,
   `tableau_alert_track_record.csv`, `tableau_monitors_vs_model.csv`.
3. Don't join them. Each chart uses one source, picked at the top of the
   **Data** pane on the left.

**The site's band colours**, to use everywhere so both look like one project:

| Band | PM2.5 (µg/m³) | Colour |
|---|---|---|
| Good | up to 30 | `#3fb950` |
| Satisfactory | 31–60 | `#7ee787` |
| Moderate | 61–90 | `#d29922` |
| Poor | 91–120 | `#db6d28` |
| Very Poor | 121–250 | `#f85149` |
| Severe | above 250 | `#a40e26` |

## 2. Sheet "Every month since 2015" (city_daily)

The opening view: each square is one month's average PM2.5.

1. Right-click `year` → **Convert to Dimension**, then **Convert to Discrete**.
   Do the same for `month`.
2. Drag `month` to **Columns** and `year` to **Rows**.
3. Drag `pm25` to **Color**. It becomes SUM; click it → **Measure → Average**.
4. On the Marks card, change **Automatic** to **Square**.
5. Bands instead of a smooth colour: **Analysis → Create Calculated Field**,
   name it `Band`:
   ```
   IF AVG([pm25]) <= 30 THEN "1 Good"
   ELSEIF AVG([pm25]) <= 60 THEN "2 Satisfactory"
   ELSEIF AVG([pm25]) <= 90 THEN "3 Moderate"
   ELSEIF AVG([pm25]) <= 120 THEN "4 Poor"
   ELSEIF AVG([pm25]) <= 250 THEN "5 Very Poor"
   ELSE "6 Severe" END
   ```
   Drag `Band` onto **Color** (it replaces pm25). Click **Color → Edit Colors**
   and set each band's colour from the table above.
6. Drag `pm25` to **Label** (Average again) and format it with no decimals.
7. Title: "Delhi's PM2.5, every month since 2015".

## 3. Sheet "Crop-burning weeks" (finding_weather_excess)

How far each half-month runs above what its weather predicts. 1.0 means "as
the weather predicts".

1. Drag `half_month` to **Columns** ("11-1" is the first half of November) and
   `excess_ratio` to **Rows**. You get bars.
2. Right-click the y-axis → **Add Reference Line** → Constant, value `1`, label
   "What the weather predicts".
3. Colour the burning season: calculated field `Burning` =
   `[half_month] = "10-2" OR [half_month] = "11-1" OR [half_month] = "11-2"`,
   on **Color**, True `#db6d28`, False grey.
4. Label `excess_ratio`, one decimal, followed by "×" (Format → Numbers →
   Custom, suffix ×).
5. Title: "Early November runs at 2.1× its weather's prediction; December only
   1.1–1.2×".

## 4. Sheet "Worst stations" (stations)

1. Drag `short_name` to **Rows** and `avg_pm25` to **Columns** (Average).
2. Click the sort button on the toolbar so the worst is on top.
3. Calculated field `Station band` (same as step 2.5, with `[avg_pm25]` instead
   of `AVG([pm25])`, and no AVG), on **Color**, with the band colours.
4. Label `avg_pm25`, no decimals.
5. Title: "Average PM2.5 by station, 2015–2026".

**Optional small map:** new sheet, double-click `longitude` then `latitude`
(Tableau recognises them), set both to **Dimension**, put `Station band` on
Color and `short_name` on Tooltip.

## 5. Sheet "Choosing an alert" (finding_alert_rules)

Seven candidate rules: how many first bad days each warned of, against how many
false alerts it sent. This is the trade-off you chose from.

1. Drag `split` to **Filters**, keep only `test`.
2. Drag `false_alerts_per_30d` to **Columns** and `onset_recall` to **Rows**
   (both as Average, or Dimension, either works with one row each).
3. Drag `rule` to **Label** and to **Detail**. Marks: **Circle**, size up a bit.
4. Reference line on the x-axis: Constant `4`, label "False-alert limit".
5. Highlight the chosen one: calculated field `Chosen` =
   `STARTSWITH([rule], "E ")`, on **Color** (True `#f85149`, False grey).
6. Format `onset_recall` as a percentage.
7. Title: "Rule E: 69% of first bad days warned, under 4 false alerts a month".

## 6. Sheet "Did it hold up?" (tableau_alert_track_record)

Every test the alert has faced, in time order. **Keep this next to the previous
sheet:** the 69% alone overstates it.

1. Drag `period` and then `where` to **Rows**, and `pct_warned` to **Columns**.
2. Right-click `period` → **Sort** → Manual, and keep the file's order (Tableau
   may sort the two "2025–26" rows together; that's fine).
3. Drag `verdict` to **Color**: pass `#3fb950`, fail `#f85149`, chosen here
   grey.
4. Reference line at `50`, label "Pass mark: 50%".
5. Label: drag `warned` and `first_bad_days` to **Label**, then click **Label →
   Text** and write `<warned> of <first_bad_days>`.
6. Tooltip: add `test`, `rule` and `false_alerts_per_month`.
7. Title: "In Delhi it passed 2 of 3 later tests; India's version passed in 12
   cities".

## 7. Sheet "Monitors vs model" (tableau_monitors_vs_model)

Each city's winter PM2.5 as a share of Delhi's, by official monitors and by the
CAMS model. On the northern plain they disagree badly.

1. Drag `city` to **Rows** and `city_group` to **Filters** (keep Plain and
   Delhi, or all of them).
2. Drag `monitors_vs_delhi` to **Columns**, then drag `cams_vs_delhi` onto the
   same axis (drop it on the axis when the double-ruler icon shows). Tableau
   makes **Measure Values** with both.
3. Marks: **Circle**. `Measure Names` goes on **Color** (monitors `#d29922`,
   model `#8b949e`).
4. Format both as percentages.
5. Title: "Plain cities: monitors say about 35% of Delhi's PM2.5, the model about
   93%".

## 8. The dashboard, and publishing

1. Click **New Dashboard** (the icon at the bottom with four squares).
2. On the left, **Size → Fixed size**, 1200 × 1600 (it scrolls on the profile
   page, which is fine).
3. Drag sheets in. A layout that reads well top to bottom:
   - title text (drag **Text** from Objects): "Delhi and India's air:
     2015–2026", with one line under it: "Data: CPCB via Kaggle, CPCB and
     OpenAQ; weather ERA5; analysis in SQL. Live site: aqi-sql.onrender.com"
   - "Every month since 2015", full width
   - "Crop-burning weeks" | "Worst stations"
   - "Choosing an alert" | "Did it hold up?"
   - "Monitors vs model", full width
4. Hide each sheet's own colour legend if it repeats, but keep one band legend.
5. **File → Save to Tableau Public As…**, sign in, name it "Delhi and India air
   quality". It opens in your browser when done.
6. On the web page, click the settings gear: turn on **Show Viz on Profile** and
   decide whether to allow downloads (allowing is fine, the data is public).
7. Copy the link for the README, the site's Method page and your resume.

## If something looks wrong

| Problem | Fix |
|---|---|
| Numbers far too big | The field is on SUM: click it → Measure → Average |
| Years or months show as a continuous axis | Right-click → Convert to Discrete |
| A chart uses the wrong file | Check the data source selected at the top of the Data pane |
| Colours don't match the site | Color → Edit Colors, and type the hex codes from the table |
| Lost work | Tableau Public only saves online: publish again under the same name |
