import { ReactNode } from 'react';
import { StateSetter } from '../types';

export default function Modal(props: { children: ReactNode, visible: boolean, setVisible: StateSetter<boolean>}) {
  return (
    props.visible && (
      <div>
        <button onClick={() => props.setVisible(false)}>
          &times;
        </button>
        {props.children}
      </div>
    )
  );
};