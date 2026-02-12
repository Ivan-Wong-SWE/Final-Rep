import { ReactNode } from 'react';

export default function Navbar(props: { children?: ReactNode, colour?: string, textColour?: string }) {
  const navbar_pages = [
    { label: 'Dashboard', href: '/dashboard' },
    // { label: 'Profile', href: '#about' },
    { label: 'History', href: '/history' },
    // { label: 'Session', href: '#contact' },
    // { label: 'Exercises', href: '#contact' },
  ]

  return (
    <nav className="Navbar">
      <div className="Navbar-Container">
        <a href="/">Final-Rep</a>
        
        <ul className="nav-menu">
          {navbar_pages.map((item, index) => (
            <li key={index} className="nav-item">
              <a href={item.href} className="nav-link">
                {item.label}
              </a>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}