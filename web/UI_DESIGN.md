# Frontend Design Specification

## Product
An open-source cyber range platform

## Design direction
- Modern professional SaaS application
- Dark theme as default
- Minimalist, clean interface
- Inspired by Linear, Vercel and modern security platforms
- Avoid excessive gradients and unnecessary animations
- Use React, Tailwind CSS and Radix UI and leverage tremor components https://www.tremor.so/

## Layout
- Fixed left sidebar
- Main content area
- Top navigation with search and user settings
- Responsive design
- Consistent spacing and typography

## Color palette
- Background: #0B0F19
- Sidebar: #111827
- Cards: #161E2E
- Primary: #00A76F
- Accent: #FFAB00
- Text: #F9FAFB
- Muted text: #9CA3AF
- Borders: #273244

## Components
- Reusable sidebar navigation
- Dashboard cards
- Data tables with sorting and filtering
- Search and filter components
- Status badges
- Charts
- Modal dialogs
- Forms and notifications

## Requirements
- Use reusable components
- Keep frontend and backend separated
- Use existing backend API in api folder
- Do not introduce mock data into production
- Support responsive layouts
- Maintain consistent design across all pages
- Protect website with a login page