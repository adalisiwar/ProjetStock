import os

splits = ["train", "val", "test"]
base_path = "SKU110K_cleaned"

report_lines = []


def verifier_split(split):
    """Check image/label alignment for a split."""
    img_dir = os.path.join(base_path, "images", split)
    lbl_dir = os.path.join(base_path, "labels", split)

    img_files = {os.path.splitext(f)[0] for f in os.listdir(img_dir) if f.endswith(".jpg")}
    lbl_files = {os.path.splitext(f)[0] for f in os.listdir(lbl_dir) if f.endswith(".txt")}

    missing_labels = img_files - lbl_files
    orphan_labels = lbl_files - img_files

    report_lines.append(f"\nVérification de: {split}")
    report_lines.append(f"Total images: {len(img_files)}")
    report_lines.append(f"Total labels: {len(lbl_files)}")
    report_lines.append(f"Images sans label: {len(missing_labels)}")
    report_lines.append(f"Labels sans image: {len(orphan_labels)}")

    if missing_labels:
        report_lines.append(f"  Exemples images sans label: {sorted(list(missing_labels))[:3]}")
    if orphan_labels:
        report_lines.append(f"  Exemples labels orphelins: {sorted(list(orphan_labels))[:3]}")

    return len(missing_labels) == 0 and len(orphan_labels) == 0


# Run verification across all splits
all_good = True
for split in splits:
    result = verifier_split(split)
    all_good = all_good and result

# Summary
report_lines.append("\nRésultat général:")
if all_good:
    report_lines.append("Dataset parfaitement aligné. Vous pouvez commencer le training.")
else:
    report_lines.append("Problèmes détectés. Veuillez corriger avant d'entraîner le modèle.")

# Save report
with open("verif_report.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(report_lines))

# Console output
print("\n".join(report_lines))
