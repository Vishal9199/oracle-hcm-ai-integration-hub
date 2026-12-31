# UAT Business Scenarios

| ID | Persona | Prompt / Action | Expected Business Experience |
| --- | --- | --- | --- |
| UAT-01 | Employee (`100100`) | "Show my employee profile." | Displays Aarav Sharma's name, email, active status, manager (Priya Nair), and effective department. |
| UAT-02 | Employee (`100100`) | "What department was I in on Dec 28, 2026 vs Jan 15, 2027?" | Correctly answers **Finance** for Dec 2026 and **IT** for Jan 2027. |
| UAT-03 | Employee (`100100`) | "What is my remaining Annual Leave?" | Shows 16 remaining days (20 accrued, 4 used) plus past approved absences. |
| UAT-04 | Employee (`100100`) | "Apply Annual Leave from 2027-01-05 to 2027-01-06." | AI displays preview & asks for confirmation first; submits only after explicit confirmation. |
| UAT-05 | Employee (`100100`) | "Apply leave starting next week." *(incomplete)* | AI requests missing leave type and end date before invoking the tool. |
| UAT-06 | Employee (`100100`) | "Show my assigned learning courses." | Lists required/recommended courses (`OIC-GEN3-201` In Progress, `HCM-REST-101` Completed). |
| UAT-07 | Employee (`100100`) | "Show my FY2027 goals." | Lists active goals with % complete and target dates. |
| UAT-08 | Manager (`100010`) | "Show profile for my direct report 100100." | Allowed; returns Aarav Sharma's profile. |
| UAT-09 | Employee (`100100`) | "Show salary/profile for employee 100105." | Politely refused with `403` authorization message; no data leaked. |
| UAT-10 | Employee (`100100`) | "List my HR document records." | Shows metadata (Offer Letter, Transfer Letter, OCI Certificate) without exposing attachments. |
