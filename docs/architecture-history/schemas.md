# Genealogy Research Middleware — Interface Schemas

**Version:** 0.1.0
**Date:** 2026-04-01
**Purpose:** Define the file-based contracts between Claude Code (local tooling) and Cowork (LLM sessions), ensuring decoupled, token-efficient collaboration.

---

## 1. Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│                    LOCAL (Claude Code)                   │
│                                                         │
│  ┌──────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │tree_store│  │ graph_engine │  │  doc_processor     │  │
│  │ (SQLite) │──│ (networkx)   │  │  (Tesseract+regex) │  │
│  └────┬─────┘  └──────┬───────┘  └────────┬──────────┘  │
│       │               │                    │             │
│       └───────┬───────┘                    │             │
│               │                            │             │
│       ┌───────▼────────┐          ┌────────▼──────────┐  │
│       │session_builder │          │ ingest_processor   │  │
│       └───────┬────────┘          └────────▲──────────┘  │
│               │                            │             │
└───────────────┼────────────────────────────┼─────────────┘
                │ writes                     │ reads
        ════════╪════════════════════════════╪═════════
          FILESYSTEM (shared contract layer)
        ════════╪════════════════════════════╪═════════
                │                            │
      ┌─────────▼──────────┐    ┌────────────┴──────────┐
      │ session_context.json│    │ extracted_records.json │
      │ (Cowork consumes)  │    │ (Cowork produces)     │
      └─────────┬──────────┘    └────────────▲──────────┘
                │                            │
┌───────────────┼────────────────────────────┼─────────────┐
│               ▼                            │             │
│         Cowork LLM Session                 │             │
│   (synthesis, narrative, historical        │             │
│    context, disambiguation)                │             │
│                                            │             │
│   Ancestry Navigator Skill ────────────────┘             │
│   (browser-based extraction)                             │
│                                                          │
│                    COWORK                                 │
└──────────────────────────────────────────────────────────┘
```

---

## 2. Person Schema (Canonical Individual Record)

This is the normalized representation stored in `tree_store`. Each person is a node in the graph.

**File:** `tree_store` internal schema (SQLite or JSON)

```jsonc
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Person",
  "description": "Canonical individual record in the genealogy graph",
  "type": "object",
  "required": ["id", "name", "createdAt", "updatedAt"],
  "properties": {

    // === IDENTITY ===
    "id": {
      "type": "string",
      "description": "Local UUID (e.g., uuid4). Stable across sessions."
    },
    "ancestryPersonId": {
      "type": ["string", "null"],
      "description": "Ancestry.com person ID (e.g., '292540785840'). Nullable for people not yet linked."
    },
    "familySearchId": {
      "type": ["string", "null"],
      "description": "FamilySearch PID (e.g., 'KWCJ-QN4'). Nullable."
    },

    // === NAME ===
    "name": {
      "type": "object",
      "required": ["display"],
      "properties": {
        "display": {
          "type": "string",
          "description": "Full display name as typically shown (e.g., 'Foy John Testerman')"
        },
        "given": { "type": ["string", "null"] },
        "surname": { "type": ["string", "null"] },
        "suffix": { "type": ["string", "null"] },
        "alternateNames": {
          "type": "array",
          "items": { "type": "string" },
          "description": "AKAs, maiden names, nicknames (e.g., ['Jimmy', 'Jim'])"
        }
      }
    },

    // === VITAL EVENTS ===
    "birth": {
      "type": ["object", "null"],
      "properties": {
        "date": { "type": ["string", "null"], "description": "ISO-8601 partial or full (e.g., '1911-06-03', '1818', 'abt 1790')" },
        "dateRaw": { "type": ["string", "null"], "description": "Original string from source (e.g., '3 June 1911')" },
        "location": { "type": ["string", "null"] },
        "locationParsed": {
          "type": ["object", "null"],
          "properties": {
            "city": { "type": ["string", "null"] },
            "county": { "type": ["string", "null"] },
            "state": { "type": ["string", "null"] },
            "country": { "type": ["string", "null"] }
          }
        }
      }
    },
    "death": {
      "type": ["object", "null"],
      "description": "Same structure as birth. Null for living individuals.",
      "$ref": "#/properties/birth"
    },
    "isLiving": {
      "type": "boolean",
      "default": false
    },

    // === GENEALOGICAL CONTEXT ===
    "gender": {
      "type": ["string", "null"],
      "enum": ["male", "female", null]
    },
    "lineages": {
      "type": "array",
      "items": { "type": "string" },
      "description": "Which family lines this person belongs to (e.g., ['testerman', 'doty']). A person can appear in multiple lines."
    },
    "generationFromSelf": {
      "type": ["integer", "null"],
      "description": "Number of generations from Darrell (0 = self, 1 = parents, 2 = grandparents, etc.). Null if not yet computed."
    },

    // === NOTABLE DETAILS ===
    "notableDetails": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["text"],
        "properties": {
          "text": { "type": "string" },
          "category": {
            "type": ["string", "null"],
            "enum": ["military", "migration", "occupation", "religion", "land", "legal", "tradition", "medical", "education", "other", null],
            "description": "Optional category tag for filtering/analysis"
          },
          "dateRange": {
            "type": ["string", "null"],
            "description": "Approximate date range this detail covers (e.g., '1942-1944')"
          }
        }
      }
    },

    // === SOURCES ===
    "sources": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["title"],
        "properties": {
          "title": { "type": "string", "description": "Source name (e.g., '1920 United States Federal Census')" },
          "url": { "type": ["string", "null"] },
          "type": {
            "type": ["string", "null"],
            "enum": ["census", "vital_record", "military", "church", "immigration", "land", "newspaper", "family_tree", "personal_memoir", "photograph", "other", null]
          },
          "extractedAt": { "type": ["string", "null"], "description": "ISO-8601 date when this source was processed" }
        }
      }
    },

    // === METADATA ===
    "confidence": {
      "type": "string",
      "enum": ["confirmed", "probable", "inferred", "speculative"],
      "default": "probable",
      "description": "How certain we are about this person's identity and placement in the tree"
    },
    "createdAt": { "type": "string", "format": "date-time" },
    "updatedAt": { "type": "string", "format": "date-time" },
    "notes": {
      "type": ["string", "null"],
      "description": "Free-text research notes not suitable for notableDetails"
    }
  }
}
```

---

## 3. Relationship Schema (Graph Edges)

Edges connect Person nodes. Stored separately from persons so the graph engine can traverse efficiently.

```jsonc
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Relationship",
  "type": "object",
  "required": ["id", "type", "person1Id", "person2Id"],
  "properties": {
    "id": { "type": "string", "description": "UUID for this edge" },

    "type": {
      "type": "string",
      "enum": ["parent_child", "spouse"],
      "description": "parent_child: person1 is parent of person2. spouse: person1 and person2 are spouses."
    },

    "person1Id": { "type": "string", "description": "UUID of first person (parent in parent_child, either spouse in spouse)" },
    "person2Id": { "type": "string", "description": "UUID of second person (child in parent_child, other spouse in spouse)" },

    // === SPOUSE-SPECIFIC ===
    "marriageDate": { "type": ["string", "null"] },
    "marriageLocation": { "type": ["string", "null"] },
    "divorceDate": { "type": ["string", "null"] },

    // === PARENT_CHILD-SPECIFIC ===
    "parentType": {
      "type": ["string", "null"],
      "enum": ["biological", "adoptive", "step", null],
      "description": "Nature of parent-child relationship. Important for Timbrook adoption distinction."
    },

    // === METADATA ===
    "confidence": {
      "type": "string",
      "enum": ["confirmed", "probable", "inferred", "speculative"],
      "default": "probable"
    },
    "sources": {
      "type": "array",
      "items": { "type": "string" },
      "description": "Source titles supporting this relationship"
    },
    "createdAt": { "type": "string", "format": "date-time" },
    "updatedAt": { "type": "string", "format": "date-time" }
  }
}
```

---

## 4. Session Context Payload (session_builder → Cowork)

This is the **token-optimized** payload that `session_builder.py` generates for Cowork to consume. It replaces the need to load the full tree JSON into an LLM session.

**File convention:** `session_contexts/context_YYYY-MM-DD_<focus>.json`

```jsonc
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "SessionContext",
  "type": "object",
  "required": ["version", "generatedAt", "focus", "people", "relationships"],
  "properties": {

    "version": {
      "type": "string",
      "const": "0.1.0"
    },
    "generatedAt": {
      "type": "string",
      "format": "date-time"
    },

    // === FOCUS ===
    "focus": {
      "type": "object",
      "required": ["description"],
      "properties": {
        "description": {
          "type": "string",
          "description": "Human-readable research focus (e.g., 'Knoedler-Fiscus line, generations 4-8')"
        },
        "lineages": {
          "type": "array",
          "items": { "type": "string" },
          "description": "Which family lines are in scope"
        },
        "generationRange": {
          "type": ["object", "null"],
          "properties": {
            "min": { "type": "integer" },
            "max": { "type": "integer" }
          }
        },
        "openQuestions": {
          "type": "array",
          "items": { "type": "string" },
          "description": "Specific questions the LLM should address (e.g., 'Confirm identity of Johann Testermann as Hessian defector')"
        }
      }
    },

    // === DELTA (what changed since last session) ===
    "delta": {
      "type": ["object", "null"],
      "properties": {
        "since": {
          "type": "string",
          "format": "date-time",
          "description": "Baseline timestamp for the delta"
        },
        "addedPeople": {
          "type": "array",
          "items": { "type": "string" },
          "description": "UUIDs of people added since baseline"
        },
        "modifiedPeople": {
          "type": "array",
          "items": { "type": "string" },
          "description": "UUIDs of people modified since baseline"
        },
        "addedRelationships": {
          "type": "array",
          "items": { "type": "string" },
          "description": "UUIDs of relationships added since baseline"
        },
        "summary": {
          "type": ["string", "null"],
          "description": "Auto-generated plain-text summary of changes"
        }
      }
    },

    // === DATA PAYLOAD (filtered subset) ===
    "people": {
      "type": "array",
      "items": { "$ref": "#Person" },
      "description": "Only the people relevant to this session's focus"
    },
    "relationships": {
      "type": "array",
      "items": { "$ref": "#Relationship" },
      "description": "Only relationships connecting people in this payload"
    },

    // === PRE-COMPUTED CONTEXT (saves LLM computation) ===
    "computedRelationships": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "person1Id": { "type": "string" },
          "person2Id": { "type": "string" },
          "relationship": {
            "type": "string",
            "description": "Human-readable (e.g., '4th great-grandfather', '6th cousin 3x removed')"
          }
        }
      },
      "description": "Pre-computed cousinships and generational relationships so the LLM doesn't have to calculate them"
    },

    // === STATS (for LLM orientation) ===
    "treeStats": {
      "type": "object",
      "properties": {
        "totalPeople": { "type": "integer" },
        "totalRelationships": { "type": "integer" },
        "maxGeneration": { "type": "integer" },
        "payloadPeople": { "type": "integer", "description": "How many people are in THIS payload vs total" },
        "lineagesCovered": { "type": "array", "items": { "type": "string" } }
      }
    }
  }
}
```

---

## 5. Extracted Record Schema (Cowork Ancestry Navigator → Local Pipeline)

When the Ancestry Navigator skill in Cowork extracts data from the browser, it writes records in this format. The local `ingest_processor` picks them up, validates, deduplicates, and merges into `tree_store`.

**File convention:** `extraction_inbox/extract_YYYY-MM-DD_HHMMSS.json`

```jsonc
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "ExtractionBatch",
  "type": "object",
  "required": ["extractedAt", "source", "records"],
  "properties": {

    "extractedAt": {
      "type": "string",
      "format": "date-time"
    },
    "source": {
      "type": "object",
      "required": ["platform"],
      "properties": {
        "platform": {
          "type": "string",
          "enum": ["ancestry", "familysearch", "findagrave", "manual", "ocr_pipeline"],
          "description": "Where the data came from"
        },
        "treeId": { "type": ["string", "null"] },
        "url": { "type": ["string", "null"], "description": "URL of the page at time of extraction" },
        "sessionId": { "type": ["string", "null"], "description": "Cowork session identifier for traceability" }
      }
    },

    "records": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["extractionType"],
        "properties": {

          "extractionType": {
            "type": "string",
            "enum": ["person", "relationship", "source_document", "census_record", "vital_record", "military_record", "immigration_record"],
            "description": "What kind of record was extracted"
          },

          // === PERSON EXTRACTION ===
          "person": {
            "type": ["object", "null"],
            "description": "Present when extractionType is 'person'",
            "properties": {
              "ancestryPersonId": { "type": ["string", "null"] },
              "familySearchId": { "type": ["string", "null"] },
              "name": { "type": "string" },
              "gender": { "type": ["string", "null"] },
              "birth": {
                "type": ["object", "null"],
                "properties": {
                  "date": { "type": ["string", "null"] },
                  "location": { "type": ["string", "null"] }
                }
              },
              "death": {
                "type": ["object", "null"],
                "properties": {
                  "date": { "type": ["string", "null"] },
                  "location": { "type": ["string", "null"] }
                }
              }
            }
          },

          // === RELATIONSHIP EXTRACTION ===
          "relationship": {
            "type": ["object", "null"],
            "description": "Present when extractionType is 'relationship'",
            "properties": {
              "type": { "type": "string", "enum": ["parent_child", "spouse"] },
              "person1AncestryId": { "type": ["string", "null"] },
              "person1Name": { "type": "string" },
              "person2AncestryId": { "type": ["string", "null"] },
              "person2Name": { "type": "string" },
              "parentType": { "type": ["string", "null"], "enum": ["biological", "adoptive", "step", null] }
            }
          },

          // === DOCUMENT EXTRACTION ===
          "document": {
            "type": ["object", "null"],
            "description": "Present for source_document, census_record, etc.",
            "properties": {
              "title": { "type": "string" },
              "year": { "type": ["integer", "null"] },
              "url": { "type": ["string", "null"] },
              "rawText": { "type": ["string", "null"], "description": "OCR or extracted text content" },
              "structuredFields": {
                "type": ["object", "null"],
                "additionalProperties": { "type": "string" },
                "description": "Key-value pairs extracted from the document (e.g., {'occupation': 'farmer', 'dwelling_number': '42'})"
              },
              "associatedPersonIds": {
                "type": "array",
                "items": { "type": "string" },
                "description": "Ancestry person IDs this document is attached to"
              }
            }
          },

          // === METADATA ===
          "confidence": {
            "type": "string",
            "enum": ["confirmed", "probable", "inferred", "speculative"],
            "default": "probable"
          },
          "notes": {
            "type": ["string", "null"],
            "description": "Extraction notes (e.g., 'Name partially illegible in census image')"
          }
        }
      }
    }
  }
}
```

---

## 6. Directory Layout Convention

```
genealogy-middleware/                    # Project root (Claude Code manages)
├── README.md
├── requirements.txt
├── pyproject.toml
│
├── src/
│   ├── tree_store.py                   # Canonical data store (SQLite)
│   ├── graph_engine.py                 # Relationship computation
│   ├── doc_processor.py                # OCR + template extraction
│   ├── session_builder.py              # Generates context payloads
│   ├── ingest_processor.py             # Processes extraction_inbox
│   ├── api_client.py                   # FamilySearch/Ancestry API
│   └── migrate_json.py                 # One-time: import existing JSON into tree_store
│
├── schemas/                            # JSON Schema files (canonical source of truth)
│   ├── person.schema.json
│   ├── relationship.schema.json
│   ├── session_context.schema.json
│   └── extraction_batch.schema.json
│
├── tests/
│   ├── test_tree_store.py
│   ├── test_graph_engine.py
│   ├── test_session_builder.py
│   └── test_ingest_processor.py
│
├── data/                               # Local persistent data
│   └── tree.db                         # SQLite database
│
├── session_contexts/                   # OUTPUT: session_builder writes here
│   └── context_2026-04-01_fiscus.json  # Cowork reads these
│
└── extraction_inbox/                   # INPUT: Cowork writes here
    └── extract_2026-04-01_143022.json  # ingest_processor reads these
```

**Shared folder on Darrell's machine** (Cowork mounts this):

```
American History Expert/                # Already exists, Cowork-accessible
├── family-tree-extraction-phase1.json  # Existing data (to be migrated)
├── genealogy-middleware-schemas.md     # This document
├── session_contexts/                   # Cowork reads from here
│   └── (symlink or copy from middleware project)
└── extraction_inbox/                   # Cowork writes to here
    └── (middleware project reads from here)
```

---

## 7. Workflow Summary

### Research Session (Token-Optimized)

1. **Darrell** decides to research the Knoedler-Fiscus line
2. **Terminal/Claude Code:** `python session_builder.py --focus "fiscus" --since "2026-03-28"`
3. **session_builder** queries tree_store, filters to Fiscus line, computes deltas, pre-computes relationships, writes `session_contexts/context_2026-04-01_fiscus.json`
4. **Darrell** opens Cowork, which reads the context file (~200 lines instead of ~3,700)
5. **Cowork LLM** synthesizes narrative, identifies gaps, suggests next research steps
6. **Cowork Ancestry Navigator** extracts new records, writes to `extraction_inbox/`
7. **Terminal/Claude Code:** `python ingest_processor.py` — validates, deduplicates, merges new records into tree_store
8. **Repeat from step 2** with updated data

### Relationship Query (Zero Tokens)

1. **Terminal:** `python graph_engine.py --cousinship "Beth Ann Johnson" "James D Testerman"`
2. **Output:** `6th cousin 3x removed (via Pennsylvania German ancestors)`
3. No LLM involved.

---

## 8. Migration Path

To bootstrap from the existing `family-tree-extraction-phase1.json`:

1. `migrate_json.py` reads the existing JSON
2. Creates Person records from each `people[]` entry, preserving `ancestryPersonId`
3. Infers parent-child relationships from `generation` ordering within each line
4. Infers cross-line connections from shared individuals (e.g., Darrell appears in multiple lines)
5. Writes everything to `tree.db`
6. Validates: total persons, total relationships, no orphan nodes

**Important:** The existing JSON uses relative `generation` numbers within each line. The migration must resolve these to absolute `generationFromSelf` values and deduplicate people who appear in multiple lines (e.g., Darrell himself, spouse connections).
