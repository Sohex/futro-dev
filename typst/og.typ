#let title = sys.inputs.title
#let section = sys.inputs.section
#let accent = rgb("#9cc2a6")
#set page(width: 1200pt, height: 630pt, margin: (x: 84pt, y: 60pt), fill: rgb("#171511"))
#set text(font: "Iosevka Custom", fill: rgb("#ddd6c6"), size: 36pt)
#set par(leading: 0.45em)

#let label(body) = text(size: 32pt, fill: accent, tracking: 0.12em, upper(body))
#if section in ("home", "resume") {
  let resume = yaml("/data/resume.yaml")
  let role = if section == "home" { yaml("/data/person.yaml").jobTitle } else { resume.title }
  place(left + horizon, dy: -52pt, image("/assets/headshot-mask-120-dark.webp",
    width: 240pt, scaling: "pixelated"))
  place(left + horizon, dx: 300pt, dy: -52pt, stack(
    dir: ttb, spacing: 36pt,
    if section == "resume" { label(title) },
    text(size: 106pt, resume.name),
    text(size: 42pt, fill: accent, role),
  ))
} else {
  place(top + left, dy: 18pt, label(if lower(title) == section { sys.inputs.author } else { section }))
  // Wrapped height alone misses words that overflow the line.
  place(left + horizon, dy: -10pt, context {
    let width = 1032pt
    let words = title.split()
    for size in range(112, 39, step: -4) {
      let heading = text(size: size * 1pt, title)
      let fits = words.all(word => measure(text(size: size * 1pt, word)).width <= width)
      if fits and measure(heading, width: width).height <= 310pt {
        return heading
      }
    }
    panic("Card title too long: " + title)
  })
}

#place(bottom + left, dy: 16pt, dx: -20pt, image("/static/favicon.svg", width: 120pt))
#place(bottom + right, dy: -28pt, text(fill: accent)[futro.dev])
