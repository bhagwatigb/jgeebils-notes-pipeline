import json
import re
import pandas as pd

INPUT_CSV = "jgeebils_master_17_26.csv"
OUTPUT_JSON = "taxonomy_manifest.json"

CHAPTER_MAP = {
    "Physics": "Physics & Biophysics",
    "Biophysics": "Physics & Biophysics",
    "Biophysics & Imaging": "Physics & Biophysics",
    "Thermodynamics": "Physics & Biophysics",
    "Space Science": "Physics & Biophysics",
    "Chemistry": "Chemistry & Biochemistry",
    "Biochemistry": "Chemistry & Biochemistry",
    "Analytical Biochemistry": "Chemistry & Biochemistry",
    "Biology": "Core Biology (Cell, Molecular & Physiology)",
    "Molecular Biology": "Core Biology (Cell, Molecular & Physiology)",
    "Cell Biology": "Core Biology (Cell, Molecular & Physiology)",
    "Physiology": "Core Biology (Cell, Molecular & Physiology)",
    "Botany": "Core Biology (Cell, Molecular & Physiology)",
    "Developmental Biology": "Core Biology (Cell, Molecular & Physiology)",
    "Systems Biology": "Core Biology (Cell, Molecular & Physiology)",
    "Microbiology": "Core Biology (Cell, Molecular & Physiology)",
    "Genetics & Evolution": "Genetics, Genomics & Evolution",
    "Genetics": "Genetics, Genomics & Evolution",
    "Evolution": "Genetics, Genomics & Evolution",
    "Genomics": "Genetics, Genomics & Evolution",
    "Ecology": "Ecology, Environment & Behavior",
    "Ecology & Evolution": "Ecology, Environment & Behavior",
    "Environmental Science": "Ecology, Environment & Behavior",
    "Behavioral Biology": "Ecology, Environment & Behavior",
    "Mathematics": "Mathematics, Statistics & Computation",
    "Mathematics & Statistics": "Mathematics, Statistics & Computation",
    "Biostatistics": "Mathematics, Statistics & Computation",
    "Computer Science": "Mathematics, Statistics & Computation",
    "General Aptitude": "General Science, Aptitude & Interdisciplinary",
    "General Science": "General Science, Aptitude & Interdisciplinary",
    "Logical Reasoning": "General Science, Aptitude & Interdisciplinary",
    "Scientific Reasoning": "General Science, Aptitude & Interdisciplinary",
    "Scientific Method": "General Science, Aptitude & Interdisciplinary",
    "Interdisciplinary": "General Science, Aptitude & Interdisciplinary",
}

TOPIC_CHAPTER_OVERRIDE = {
    "Classical Genetics": "Genetics, Genomics & Evolution",
    "Mendelian Genetics": "Genetics, Genomics & Evolution",
    "Population Genetics": "Genetics, Genomics & Evolution",
    "Evolutionary Biology": "Genetics, Genomics & Evolution",
    "Population Ecology": "Ecology, Environment & Behavior",
    "Calculus": "Mathematics, Statistics & Computation",
    "Combinatorics": "Mathematics, Statistics & Computation",
    "Probability": "Mathematics, Statistics & Computation",
    "Statistics": "Mathematics, Statistics & Computation",
    "Logical Reasoning": "Mathematics, Statistics & Computation",
    "Kinematics": "Physics & Biophysics",
    "Biomechanics": "Physics & Biophysics",
    "Biophysics": "Physics & Biophysics",
    "Thermodynamics": "Physics & Biophysics",
    "Solid State": "Physics & Biophysics",
    "Enzymology": "Chemistry & Biochemistry",
    "Biochemistry": "Chemistry & Biochemistry",
    "Analytical Biochemistry": "Chemistry & Biochemistry",
    "Bioenergetics": "Chemistry & Biochemistry",
    "Chemical Biology": "Chemistry & Biochemistry",
    "Structural Biology": "Chemistry & Biochemistry",
    "Cell Biology": "Core Biology (Cell, Molecular & Physiology)",
    "Molecular Biology": "Core Biology (Cell, Molecular & Physiology)",
    "Microbiology": "Core Biology (Cell, Molecular & Physiology)",
}

CHAPTER_ORDER = [
    "Core Biology (Cell, Molecular & Physiology)",
    "Genetics, Genomics & Evolution",
    "Ecology, Environment & Behavior",
    "Chemistry & Biochemistry",
    "Physics & Biophysics",
    "Mathematics, Statistics & Computation",
    "General Science, Aptitude & Interdisciplinary",
]

def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")

def main():
    df = pd.read_csv(INPUT_CSV, sep="|")
    df = df[df["Major_Chapter"].str.strip() != "Removed"].copy()

    for col in ["QP_Name", "Q_Number", "Major_Chapter", "Topic", "Specific_Concept"]:
        df[col] = df[col].astype(str).str.strip()

    df["Mapped_Chapter"] = df["Major_Chapter"].map(CHAPTER_MAP)
    unmapped = df[df["Mapped_Chapter"].isna()]["Major_Chapter"].unique().tolist()
    if unmapped:
        raise ValueError(f"Unmapped Major_Chapter values found: {unmapped}")

    topic_to_chapter = {}
    for topic, grp in df.groupby("Topic"):
        if topic in TOPIC_CHAPTER_OVERRIDE:
            topic_to_chapter[topic] = TOPIC_CHAPTER_OVERRIDE[topic]
        else:
            topic_to_chapter[topic] = grp["Mapped_Chapter"].mode().iloc[0]

    df["Master_Chapter"] = df["Topic"].map(topic_to_chapter)

    chapters_payload = []
    for ch_idx, chapter_name in enumerate(CHAPTER_ORDER, start=1):
        ch_df = df[df["Master_Chapter"] == chapter_name]
        topics_payload = []

        for topic_name, t_df in sorted(ch_df.groupby("Topic"), key=lambda x: (-len(x[1]), x[0])):
            concepts_payload = []
            for concept_name, c_df in t_df.groupby("Specific_Concept", sort=False):
                pyqs = []
                tags = set()
                for _, row in c_df.iterrows():
                    pyqs.append({
                        "qp_name": row["QP_Name"],
                        "q_number": row["Q_Number"],
                        "year": int(row["Year"]),
                        "raw_major_chapter": row["Major_Chapter"],
                    })
                    if pd.notna(row["Multi_Concept_Tags"]) and str(row["Multi_Concept_Tags"]).strip():
                        for tag in str(row["Multi_Concept_Tags"]).split(","):
                            tags.add(tag.strip())

                concepts_payload.append({
                    "specific_concept": concept_name,
                    "pyq_count": len(pyqs),
                    "years": sorted({p["year"] for p in pyqs}),
                    "pyq_refs": pyqs,
                    "multi_concept_tags": sorted(tags),
                })

            topics_payload.append({
                "topic": topic_name,
                "topic_slug": f"{ch_idx:02d}_{slugify(topic_name)}",
                "pyq_count": len(t_df),
                "concept_count": len(concepts_payload),
                "concepts": concepts_payload,
            })

        chapters_payload.append({
            "chapter_index": ch_idx,
            "master_chapter": chapter_name,
            "chapter_slug": f"{ch_idx:02d}_{slugify(chapter_name)}",
            "topic_count": len(topics_payload),
            "unique_concept_count": int(ch_df["Specific_Concept"].nunique()),
            "pyq_count": len(ch_df),
            "topics": topics_payload,
        })

    manifest = {
        "source_file": INPUT_CSV,
        "total_valid_pyqs": int(len(df)),
        "total_master_chapters": len(chapters_payload),
        "total_unique_topics": int(df["Topic"].nunique()),
        "total_unique_concepts": int(df["Specific_Concept"].nunique()),
        "chapters": chapters_payload,
    }

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print(f"Saved {OUTPUT_JSON} successfully.")

if __name__ == "__main__":
    main()

