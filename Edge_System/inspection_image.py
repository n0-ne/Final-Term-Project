"""Draw the shared equipment and VR tag overlays."""

from io import BytesIO

from PIL import ImageDraw, ImageFont


def annotate_inspection(image, detections, candidates, vr_tags):
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=max(16, image.width // 60))
    stroke = max(2, image.width // 240)

    def draw_box(box, caption, color, outline):
        left, top, right, bottom = (
            value * dimension for value, dimension in zip(box['bbox'], image.size * 2)
        )
        draw.rectangle((left, top, right, bottom), outline=color, width=stroke)
        draw.text((left + stroke, top + stroke), caption, font=font,
                  fill='white', stroke_width=stroke, stroke_fill=outline)

    for box in detections:
        draw_box(box, f"{box['label']} {box['confidence']:.2f}", '#2d5cdf', '#234097')
    for box in candidates:
        draw_box(box, f"laptop? {box['confidence']:.1%}", '#e8870c', '#8a4100')
    for tag in vr_tags:
        draw_box(tag, f"VR TAG {tag['asset_id']}", '#149049', '#115d33')

    output = BytesIO()
    image.save(output, format='JPEG', quality=90)
    return output.getvalue()
