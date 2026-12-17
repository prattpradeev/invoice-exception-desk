# From invoice ID to a payment recommendation

```mermaid
flowchart TD
 A[Invoice ID] --> B[Read-only evidence tool]
 D[(SQLite invoices, items, orders and receipts)] --> B
 E[AP policy and signed agreements] --> B
 B --> C[Planner reads header and orders checks]
 C --> R[Vendor risk and duplicate review]
 C --> G[Receipt and quantity review]
 C --> T[GST review]
 C -->|Order exists| P[Price and agreement review]
 R & G & T & P --> V{Flags match policy checks?}
 V -->|No| F[Retry affected call up to twice]
 F -->|Still invalid| X[Stop before ERP write]
 F -->|Corrected| H[Apply section 7.1 priority]
 V -->|Yes| H
 H --> I[Set manager review flag]
 I --> J[Append mock ERP status]
 I -->|Hold only| K[Save local vendor draft]
```

The branches show responsibilities. Execution follows the plan in sequence. A trace records each model attempt, including retries. The system compares the returned flags against the tool evidence before saving. For example, a blocked supplier who also bills too many parts is escalated internally. Quantity shortage remains in the result, and the vendor receives no draft about the fraud check.
