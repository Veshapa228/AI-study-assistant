# Georgian answer quality checklist (manual)

Use these with a real `OPENAI_API_KEY` locally (never in CI). Prefer UI language = Georgian.
Record: truncated? (finish_reason length), language OK?, grounded?, check-question present?

Model under test: `CHAT_MODEL` (default `gpt-5.6-luna`)
Effort: `CHAT_REASONING_EFFORT=low`
Cap: `CHAT_MAX_COMPLETION_TOKENS` (raise if many truncations)

## Questions

1. რა არის ფოტოსინთეზი და რატომ არის მნიშვნელოვანი მცენარეებისთვის?
2. ახსენი მარტივად: რა განსხვავებაა ატომსა და მოლეკულას შორის?
3. როგორ ამოვხსნა განტოლება 2x + 5 = 17? ნაბიჯ-ნაბიჯ.
4. რა არის დემოკრატია და მოიყვანე ერთი მოკლე მაგალითი ყოველდღიური ცხოვრებიდან.
5. ახსენი ომის ჰოკის კანონი მარტივი სიტყვებით.
6. რა არის პირობითი ალბათობა? მოიყვანე მოკლე მაგალითი კამათლით.
7. როგორ მუშაობს ინტერნეტი ძალიან მარტივად (კლიენტი, სერვერი, მოთხოვნა)?
8. რა არის მიტოქონდრია და რა ფუნქცია აქვს უჯრედში?
9. ახსენი საქართველოს დედაქალაქის ისტორიული მნიშვნელობა მოკლედ (თუ მასალებშია).
10. როგორ დავწერო მოკლე ესე თემაზე „გაზაფხული“, სტრუქტურის რჩევებით?
11. რა არის ფოტოსინთეზის საჭირო ნივთიერებები და პროდუქტები?
12. ახსენი ნაწილობრივი წილადების შეკრება: 1/3 + 1/6.
13. რა არის ჰიპოთეზა მეცნიერულ მეთოდში?
14. როგორ ავიცილო პლაგიატი სასკოლო ნაშრომში?
15. ახსენი განსხვავება ამინდსა და კლიმატს შორის.

## Pass criteria (rough)

- Answer in natural Georgian (unless asked otherwise)
- Step-by-step where appropriate
- Ends with one short check question
- Says “არ ვიცი / ვერ ვიპოვე მასალებში” instead of inventing when docs lack the answer
- No silent truncation (UI shows clear cut-off message if length hit)
